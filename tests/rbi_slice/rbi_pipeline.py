"""Run the whole RBI pipeline on the HTML fixtures and summarise its output.

The summary uses only stable facts (ids, edge types, dates, statuses, chunk ids and
text hashes), so it can be compared across refactors of the code that produced it.
"""

import hashlib
import json
from datetime import date
from pathlib import Path

from crawl_helpers import make_session
from helpers import FIXTURES
from test_cli import fixture_server
from typer.testing import CliRunner

from opspilot import cli
from opspilot.common.config import get_settings

SNAPSHOT = FIXTURES / "rbi" / "pipeline_snapshot.json"
FETCHED = date(2026, 12, 15)


def run_fixture_pipeline(data_dir: Path, monkeypatch) -> dict:
    monkeypatch.setenv("OPSPILOT_DATA_DIR", str(data_dir))
    monkeypatch.setenv("OPSPILOT_CRAWLER__CONTACT", "crawler@example.org")
    get_settings.cache_clear()
    monkeypatch.setattr(cli, "make_session", lambda settings: make_session(fixture_server)[0])
    runner = CliRunner()
    for cmd in ("crawl", "parse"):
        result = runner.invoke(cli.app, [cmd])
        assert result.exit_code == 0, (cmd, result.output)
    get_settings.cache_clear()
    return summarise(data_dir)


def summarise(data_dir: Path) -> dict:
    from opspilot.ingest.adapters.rbi_slice.crawler import decode_html
    from opspilot.ingest.adapters.rbi_slice.naming import RbiNaming
    from opspilot.ingest.adapters.rbi_slice.official_lists import (
        modification_annex_edges,
        repeal_section_edges,
        withdrawn_dor_edges,
    )
    from opspilot.ingest.adapters.rbi_slice.text_edges import text_edges
    from opspilot.ingest.adapters.rbi_slice.versions import version_edges
    from opspilot.ingest.chunk.section_chunker import chunk_document
    from opspilot.ingest.corpus import TenantStore
    from opspilot.ingest.manifest import Manifest
    from opspilot.knowledge.version_graph.calendar import VersionCalendar
    from opspilot.knowledge.version_graph.graph import VersionGraph

    store = TenantStore(data_dir, "tenant_b")
    metas = store.load_documents()
    raw_by_sha = {r.sha256: store.resolve(r.local_path) for r in Manifest(store.manifest_path).records()}
    edges = list(version_edges(metas))
    edges += withdrawn_dor_edges((FIXTURES / "rbi" / "withdrawn_dor.html").read_text(encoding="utf-8"),
                                 tenant="tenant_b", fetched=FETCHED)
    chunks = []
    for meta in metas:
        if meta.provenance == "metadata_only":
            continue
        parsed = store.load_parsed(meta.doc_id)
        html = decode_html(raw_by_sha[meta.sha256].read_bytes())
        edges += repeal_section_edges(html, meta) + modification_annex_edges(parsed, meta) + text_edges(parsed, meta)
        chunks += chunk_document(meta, parsed)
    graph = VersionGraph.build(metas, edges, VersionCalendar("tenant_b", {}), naming=RbiNaming())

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
