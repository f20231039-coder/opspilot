import json

import pytest
from rbi_fixture_server import fixture_session
from typer.testing import CliRunner

from opspilot import cli
from opspilot.common.config import get_settings
from opspilot.ingest import adapters as registry
from opspilot.ingest.adapters.rbi_slice.adapter import RbiAdapter, load_sources
from opspilot.ingest.corpus import TenantStore


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("OPSPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OPSPILOT_CRAWLER__CONTACT", "crawler@example.org")
    get_settings.cache_clear()
    monkeypatch.setitem(registry.ADAPTERS, "rbi_slice", lambda cfg, settings: RbiAdapter(
        cfg.name, load_sources()["rbi"], session_factory=fixture_session))
    yield tmp_path
    get_settings.cache_clear()


def test_fetch_ingest_stats_on_fixtures(data_dir):
    runner = CliRunner()
    for args in (["fetch", "--tenant", "tenant_b"],
                 ["ingest", "--tenant", "tenant_b", "--steps", "parse,graph,chunk"],
                 ["stats", "--tenant", "tenant_b"]):
        result = runner.invoke(cli.app, args)
        assert result.exit_code == 0, (args, result.output)

    root = data_dir / "tenant_b"
    stats = json.loads((root / "stats.json").read_text())
    assert stats["tenant"] == "tenant_b" and stats["docs_by_source"]["RBI"] > 0
    assert stats["edges"] > 0 and stats["chunks"] > 0
    store = TenantStore(data_dir, "tenant_b")
    docs = store.load_documents()
    by_id = {d.doc_id: d for d in docs}
    assert {"rbi_2025-26_100", "rbi_2025-26_101", "rbi_dpss_2025-26_141",
            "rbi_dpss_2025-26_141@2025-09-15"} <= set(by_id)  # review I-1: archive is the older one
    assert "November 11, 2026" in by_id["rbi_dpss_2025-26_141"].title
    assert len(by_id) == len(docs)  # review I-2: ids unique
    refs = {r for d in docs for r in d.refs}
    assert set(load_sources()["rbi"]["must_have"]) <= refs  # every must-have document made it
    for d in docs:
        if d.provenance != "metadata_only":
            assert store.load_parsed(d.doc_id).ok


def test_fetch_without_contact_explains(tmp_path, monkeypatch):
    monkeypatch.setenv("OPSPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OPSPILOT_CRAWLER__CONTACT", "")
    get_settings.cache_clear()
    result = CliRunner().invoke(cli.app, ["fetch", "--tenant", "tenant_b"])
    get_settings.cache_clear()
    assert result.exit_code == 2 and "OPSPILOT_CRAWLER__CONTACT" in result.output


def test_unknown_tenant_exits_2_with_list(data_dir):
    result = CliRunner().invoke(cli.app, ["ingest", "--tenant", "tenant_z"])
    assert result.exit_code == 2 and "tenant_a, tenant_b" in result.output


def test_adapter_not_built_yet_exits_2(data_dir, monkeypatch):
    monkeypatch.delitem(registry.ADAPTERS, "pydantic_docs")
    result = CliRunner().invoke(cli.app, ["ingest", "--tenant", "tenant_a", "--steps", "parse"])
    assert result.exit_code == 2 and "pydantic_docs" in result.output


def test_parse_records_bad_files_and_continues(data_dir):  # review I-5
    from opspilot.ingest.manifest import Manifest

    runner = CliRunner()
    assert runner.invoke(cli.app, ["fetch", "--tenant", "tenant_b"]).exit_code == 0
    root = data_dir / "tenant_b"
    by_path = {r.local_path: r for r in Manifest(root / "manifest.parquet").records()}
    records = list(by_path.values())  # identical fixture pages share one content-addressed file
    (root / records[0].local_path).unlink()                       # e.g. fresh clone, no raw/
    (root / records[1].local_path).write_bytes(b"\x00garbage")     # unreadable content
    result = runner.invoke(cli.app, ["ingest", "--tenant", "tenant_b", "--steps", "parse"])
    assert result.exit_code == 0, result.output
    reasons = {f["url"]: f["reason"] for f in json.loads((root / "parse_failures.json").read_text())}
    assert reasons[records[0].url] == "missing_raw"
    assert records[1].url in reasons
    assert TenantStore(data_dir, "tenant_b").load_documents()  # the rest still parsed
