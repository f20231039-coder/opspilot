"""Run the whole RBI pipeline on the HTML fixtures and summarise its output.

The summary uses only stable facts (ids, edge types, dates, statuses, chunk ids and
text hashes), so it can be compared across refactors of the code that produced it.
"""

import hashlib
import json
from datetime import date
from pathlib import Path

from helpers import FIXTURES
from rbi_fixture_server import fixture_session

from opspilot.common.config import CrawlerSettings, Settings
from opspilot.ingest.adapter import FetchContext
from opspilot.ingest.adapters.rbi_slice.adapter import RbiAdapter, load_sources

SNAPSHOT = FIXTURES / "rbi" / "pipeline_snapshot.json"
FETCHED = date(2026, 12, 15)


def run_fixture_pipeline(data_dir: Path, monkeypatch=None) -> dict:
    """Fetch, parse, build edges and chunk through the RBI adapter, offline."""
    from opspilot.ingest.chunk.section_chunker import chunk_document
    from opspilot.knowledge.version_graph.graph import VersionGraph

    adapter = RbiAdapter("tenant_b", load_sources()["rbi"], session_factory=fixture_session,
                         today=lambda: FETCHED)
    settings = Settings(data_dir=data_dir, crawler=CrawlerSettings(contact="crawler@example.org"))
    ctx = FetchContext(data_dir=data_dir, tenant="tenant_b", settings=settings)
    adapter.fetch(ctx)
    pairs = list(adapter.documents(ctx))
    docs = [d for d, _ in pairs]
    parsed = {d.doc_id: p for d, p in pairs}
    edges = adapter.edges(ctx, docs, parsed)
    graph = VersionGraph.build(docs, edges, adapter.calendar(ctx), naming=adapter.naming(ctx))
    chunks = [c for d in docs if d.provenance != "metadata_only" for c in chunk_document(d, parsed[d.doc_id])]
    return summarise(docs, graph, chunks)


def summarise(metas, graph, chunks) -> dict:
    def iso(d):
        return d.isoformat() if d else None

    return {
        "documents": sorted([m.doc_id, str(m.kind), m.provenance, iso(m.issue_date)] for m in metas),
        "edges": sorted({(e.source_doc, e.target_doc, str(e.type), iso(e.effective_date))
                         for e in (graph.history(d) for d in graph.doc_ids()) for e in e}),
        "validity": {d: [iso(f), iso(t), str(s)] for d in sorted(graph.doc_ids())
                     for f, t, s in [graph.validity(d)]},
        "unresolved": len(graph.unresolved()),
        # chunk texts per document (ids and headers changed format in F5; texts must not)
        "chunks": sorted([c.doc_id, hashlib.md5(c.text.encode()).hexdigest()] for c in chunks),
    }


# Contract renames since the snapshot was taken (F1): same documents, new kind names.
KIND_RENAMES = {"master_direction": "regulation", "withdrawal_list": "notice_list"}


def load_snapshot() -> dict:
    data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    data["documents"] = sorted([d, KIND_RENAMES.get(k, k), p, i] for d, k, p, i in data["documents"])
    data["edges"] = sorted(tuple(e) for e in data["edges"])
    # pre-F5 snapshots stored chunk ids ("<doc_id>#<para>"); compare by owning document
    data["chunks"] = sorted([cid.split("#", 1)[0], h] for cid, h in data["chunks"])
    return data


def write_snapshot(summary: dict) -> None:
    SNAPSHOT.write_text(json.dumps(summary, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
