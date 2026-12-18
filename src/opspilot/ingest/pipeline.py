"""Ingest pipeline for one tenant: fetch -> parse -> graph -> chunk -> index.

Steps always run in that order, whatever order they are asked in. Each step reads what the
previous one saved under data/<tenant>/, so any step can be re-run on its own.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from opspilot.common.config import Settings, get_settings
from opspilot.ingest.adapter import FetchContext, SourceAdapter
from opspilot.ingest.chunk.section_chunker import chunk_document
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.knowledge.version_graph.graph import VersionGraph
from opspilot.tenancy.context import TenantConfig, get_tenant, load_tenants

Step = Literal["fetch", "parse", "graph", "chunk", "index"]
STEP_ORDER: tuple[Step, ...] = ("fetch", "parse", "graph", "chunk", "index")


class StepUnavailable(RuntimeError):
    pass


class AdapterUnavailable(LookupError):
    pass


@dataclass
class IngestReport:
    tenant: str
    steps: list[str] = field(default_factory=list)
    fetched: int = 0
    skipped: int = 0
    fetch_failures: list[tuple[str, str]] = field(default_factory=list)
    documents: int = 0
    parse_failures: list[dict] = field(default_factory=list)
    edges: int = 0
    unresolved: int = 0
    chunks: int = 0
    indexed: int = 0
    revalidated: int = 0  # indexed documents whose validity the graph step refreshed


def _adapters(cfg: TenantConfig, settings: Settings, registry: Mapping) -> list[SourceAdapter]:
    out = []
    for name in cfg.adapters:
        if name not in registry:
            available = ", ".join(sorted(registry)) or "none"
            raise AdapterUnavailable(f"adapter {name!r} for {cfg.name} is not built yet; available: {available}")
        out.append(registry[name](cfg, settings))
    return out


def run_ingest(tenant: str, *, steps: set[str], refresh: bool = False, settings: Settings | None = None,
               tenants: Mapping[str, TenantConfig] | None = None,
               adapters: Mapping | None = None, embedder=None, client=None,
               refresh_index: bool = False) -> IngestReport:
    """`embedder` and `client` (Qdrant) are built from settings when the index step needs them.

    The graph step also refreshes validity in an existing index when a `client` is given or
    `refresh_index` is set (the CLI does), so a graph fix reaches search without re-embedding."""
    unknown = set(steps) - set(STEP_ORDER)
    if unknown:
        raise ValueError(f"unknown step(s) {sorted(unknown)}; steps are {', '.join(STEP_ORDER)}")
    if adapters is None:
        from opspilot.ingest.adapters import ADAPTERS

        adapters = ADAPTERS
    settings = settings or get_settings()
    cfg = get_tenant(dict(tenants if tenants is not None else load_tenants()), tenant)
    sources = _adapters(cfg, settings, adapters)
    ctx = FetchContext(data_dir=settings.data_dir, tenant=tenant, settings=settings, refresh=refresh)
    store = ctx.store
    report = IngestReport(tenant=tenant)

    docs, parsed = None, None
    for step in (s for s in STEP_ORDER if s in steps):
        report.steps.append(step)
        if step == "fetch":
            for adapter in sources:
                r = adapter.fetch(ctx)
                report.fetched += r.fetched
                report.skipped += r.skipped
                report.fetch_failures += r.failed
        elif step == "parse":
            pairs = [pair for adapter in sources for pair in adapter.documents(ctx)]
            docs = [d for d, _ in pairs]
            parsed = {d.doc_id: p for d, p in pairs}
            for doc_id, p in parsed.items():
                store.save_parsed(doc_id, p)
            store.save_documents(docs)
            report.parse_failures = list(ctx.failures)
            store.root.mkdir(parents=True, exist_ok=True)
            (store.root / "parse_failures.json").write_text(json.dumps(ctx.failures, indent=2), encoding="utf-8")
        else:
            if docs is None:
                docs, parsed = _load_parsed(store)
            if step == "graph":
                edges = [e for adapter in sources for e in adapter.edges(ctx, docs, parsed)]
                calendar = sources[0].calendar(ctx) if sources else None
                naming = sources[0].naming(ctx) if sources else None
                graph = VersionGraph.build(docs, edges, calendar, naming=naming)
                graph.save(store.graph_path)
                store.save_changes([c for adapter in sources for c in adapter.changes(ctx, docs, parsed)])
                if client is not None or (refresh_index and "index" not in steps):
                    report.revalidated = _revalidate(graph, store, settings, client)
                report.edges = graph.edge_count()
                report.unresolved = len(graph.unresolved())
            elif step == "chunk":
                chunks = [c for d in docs if d.doc_id in parsed for c in chunk_document(d, parsed[d.doc_id])]
                if settings.retrieval.chunk_context:  # contexts written by `python -m opspilot.ingest.contextualize`
                    from opspilot.ingest.contextualize import ContextCache, apply_contexts

                    chunks = apply_contexts(chunks, ContextCache(store.root / "chunk_contexts.jsonl"))
                store.save_chunks(chunks)
                report.chunks = len(chunks)
            elif step == "index":
                report.indexed = _index(store, settings, embedder, client)
    report.documents = len(docs) if docs is not None else len(store.load_documents())
    return report


def _revalidate(graph: VersionGraph, store, settings: Settings, client) -> int:
    from opspilot.knowledge.qdrant_store import open_client, refresh_validity

    owned = client is None
    if owned:
        if not settings.qdrant_url and not settings.qdrant_dir.exists():
            return 0  # no index yet
        client = open_client(settings)
    try:
        return refresh_validity(client, store.tenant, {d: graph.document(d) for d in graph.doc_ids()})
    finally:
        if owned:
            client.close()


def _index(store, settings: Settings, embedder, client) -> int:
    from opspilot.knowledge.qdrant_store import open_client, sync_chunks

    chunks = store.load_chunks()
    if not chunks or not store.graph_path.exists():
        raise StepUnavailable(f"no chunks or graph for {store.tenant}; run the graph and chunk steps first")
    graph = VersionGraph.load(store.graph_path)
    docs = {d: graph.document(d) for d in {c.doc_id for c in chunks}}  # with validity and status
    if embedder is None:
        from opspilot.knowledge.embed import embedder_from_settings

        embedder = embedder_from_settings(settings)
    owned = client is None
    client = client or open_client(settings)
    try:
        # only new or changed chunks are embedded; chunks of dropped documents are removed
        embedded, _removed, _kept = sync_chunks(client, embedder, store.tenant, [(c, docs[c.doc_id]) for c in chunks])
        return embedded
    finally:
        if owned:
            client.close()


def _load_parsed(store) -> tuple[list, dict[str, ParsedDoc]]:
    docs = store.load_documents()
    if not docs:
        raise StepUnavailable(f"no parsed documents for {store.tenant}; run the parse step first")
    parsed = {d.doc_id: store.load_parsed(d.doc_id) for d in docs if d.provenance != "metadata_only"}
    return docs, parsed
