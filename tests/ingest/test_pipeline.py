from datetime import date

import pytest
from helpers import make_doc

from opspilot.common.config import Settings
from opspilot.ingest.listing import CrawlReport
from opspilot.ingest.parse.blocks import ParsedDoc, build_blocks
from opspilot.ingest.pipeline import AdapterUnavailable, StepUnavailable, run_ingest
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.graph import DefaultNaming, VersionGraph
from opspilot.knowledge.version_graph.raw_edges import RawEdge
from opspilot.tenancy.context import TenantConfig

CFG = TenantConfig(name="tenant_a", display_name="A", adapters=["fake"], db_path="a.db", collection="a",
                   demo_users=[], allowed_tools=[])


class FakeAdapter:
    name = "fake"

    def __init__(self, cfg, settings):
        self.tenant = cfg.name
        self.calls: list[str] = []
        CALLS.append(self.calls)

    def fetch(self, ctx):
        self.calls.append("fetch")
        return CrawlReport(fetched=2)

    def documents(self, ctx):
        self.calls.append("documents")
        ctx.failures.append({"url": "u", "title": "bad", "reason": "no_text"})
        for doc_id, issued in (("old", date(2022, 1, 1)), ("new", date(2023, 6, 30))):
            parsed = ParsedDoc(source_sha256=doc_id, title=doc_id, ok=True, failure_reason=None, used_ocr=False,
                               blocks=build_blocks([("heading", doc_id, None, 1), ("text", f"{doc_id} text.", None)]))
            yield make_doc(doc_id=doc_id, tenant=self.tenant, issue_date=issued, refs=[], title=doc_id), parsed

    def edges(self, ctx, docs, parsed):
        self.calls.append("edges")
        assert {d.doc_id for d in docs} == {"old", "new"} and set(parsed) == {"old", "new"}
        return [RawEdge(tenant=self.tenant, source_doc="new", type="supersedes", target_doc="old",
                        effective_date=date(2023, 6, 30), evidence_text="x", method="official_list",
                        confidence=1.0)]

    def changes(self, ctx, docs, parsed):
        return []

    def calendar(self, ctx):
        return VersionCalendar(self.tenant, {})

    def naming(self, ctx):
        return DefaultNaming()


CALLS: list[list[str]] = []


def run(tmp_path, steps, **kw):
    return run_ingest("tenant_a", steps=steps, settings=Settings(data_dir=tmp_path),
                      tenants={"tenant_a": CFG}, adapters={"fake": FakeAdapter}, **kw)


def test_steps_run_in_order_and_write_outputs(tmp_path):
    CALLS.clear()
    report = run(tmp_path, {"chunk", "graph", "parse", "fetch"})
    assert report.steps == ["fetch", "parse", "graph", "chunk"]
    assert CALLS[0] == ["fetch", "documents", "edges"]
    assert (report.fetched, report.documents, report.edges, report.chunks) == (2, 2, 1, 2)
    root = tmp_path / "tenant_a"
    assert (root / "documents.parquet").exists() and (root / "graph.json").exists()
    assert (root / "chunks.parquet").exists() and (root / "parse_failures.json").exists()
    assert report.parse_failures == [{"url": "u", "title": "bad", "reason": "no_text"}]
    graph = VersionGraph.load(root / "graph.json")
    assert graph.validity("old")[2] == "superseded"


def test_later_steps_resume_from_saved_parse(tmp_path):
    run(tmp_path, {"parse"})
    CALLS.clear()
    report = run(tmp_path, {"graph", "chunk"})
    assert CALLS[0] == ["edges"]  # nothing re-fetched or re-parsed
    assert report.documents == 2 and report.chunks == 2


def test_graph_before_any_parse_explains(tmp_path):
    with pytest.raises(StepUnavailable, match="parse"):
        run(tmp_path, {"graph"})


def test_index_step_embeds_chunks_with_graph_validity(tmp_path):
    from helpers import FakeEmbedder
    from qdrant_client import QdrantClient

    client = QdrantClient(":memory:")
    report = run(tmp_path, {"parse", "graph", "chunk", "index"}, embedder=FakeEmbedder(), client=client)
    assert report.indexed == 2 and client.count("kb_tenant_a").count == 2
    points = {p.payload["doc_id"]: p.payload for p in client.scroll("kb_tenant_a", with_payload=True)[0]}
    assert points["old"]["status"] == "superseded" and points["old"]["valid_to_ord"] == date(2023, 6, 30).toordinal()
    run(tmp_path, {"index"}, embedder=FakeEmbedder(), client=client)  # re-index replaces, never duplicates
    assert client.count("kb_tenant_a").count == 2


def test_graph_step_refreshes_validity_in_an_existing_index(tmp_path, monkeypatch):
    from helpers import FakeEmbedder
    from qdrant_client import QdrantClient

    client = QdrantClient(":memory:")
    run(tmp_path, {"parse", "graph", "chunk", "index"}, embedder=FakeEmbedder(), client=client)
    monkeypatch.setattr(FakeAdapter, "edges", lambda self, ctx, docs, parsed: [])  # the supersession was wrong
    report = run(tmp_path, {"graph"}, client=client)
    points = {p.payload["doc_id"]: p.payload for p in client.scroll("kb_tenant_a", with_payload=True)[0]}
    assert points["old"]["status"] == "current" and report.revalidated == 2


def test_index_before_chunk_explains(tmp_path):
    from helpers import FakeEmbedder
    from qdrant_client import QdrantClient

    run(tmp_path, {"parse", "graph"})
    with pytest.raises(StepUnavailable, match="chunk"):
        run(tmp_path, {"index"}, embedder=FakeEmbedder(), client=QdrantClient(":memory:"))


def test_unknown_step_rejected(tmp_path):
    with pytest.raises(ValueError, match="crawl"):
        run(tmp_path, {"crawl"})


def test_adapter_not_built_yet(tmp_path):
    with pytest.raises(AdapterUnavailable, match="fake.*available: none"):
        run_ingest("tenant_a", steps={"parse"}, settings=Settings(data_dir=tmp_path),
                   tenants={"tenant_a": CFG}, adapters={})


def test_registry_names_rbi_and_nothing_else_imports_adapters():
    from opspilot.ingest.adapters import ADAPTERS

    assert {"rbi_slice", "pydantic_docs"} <= set(ADAPTERS)


def test_chunk_step_attaches_cached_contexts_only_when_enabled(tmp_path):
    from opspilot.ingest.contextualize import ContextCache
    from opspilot.ingest.corpus import TenantStore

    run(tmp_path, {"fetch", "parse", "graph", "chunk"})
    store = TenantStore(tmp_path, "tenant_a")
    first = store.load_chunks()[0]
    ContextCache(store.root / "chunk_contexts.jsonl").put(first, "Written context.")
    run(tmp_path, {"chunk"})
    assert all(c.context is None for c in store.load_chunks())        # off by default
    run_ingest("tenant_a", steps={"chunk"}, tenants={"tenant_a": CFG}, adapters={"fake": FakeAdapter},
               settings=Settings(data_dir=tmp_path, retrieval={"chunk_context": True}))
    got = {c.chunk_id: c.context for c in store.load_chunks()}
    assert got[first.chunk_id] == "Written context." and sum(v is not None for v in got.values()) == 1
