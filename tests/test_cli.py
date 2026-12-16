import json

import httpx
import pytest
from crawl_helpers import make_session
from helpers import FIXTURES
from typer.testing import CliRunner

from opspilot import cli
from opspilot.common.config import get_settings
from opspilot.ingest.corpus import TenantStore

FIX = FIXTURES / "rbi"
PAGES = {
    "BS_ViewMasterDirections.aspx": "md_did344.html",
    "Histid=": "hist_12896_361.html",
    "id=11566": "md_11566.html",
    "id=13141": "md_13141.html",
    "NotificationPreVersion.aspx": "prev_12896.html",
    "Id=13170": "circ_13170.html",
    "Id=13171": "circ_13171.html",
}


def fixture_server(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    name = next((f for key, f in PAGES.items() if key in url), "md_12896.html")
    return httpx.Response(200, content=(FIX / name).read_bytes())


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("OPSPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OPSPILOT_CRAWLER__CONTACT", "crawler@example.org")
    get_settings.cache_clear()
    monkeypatch.setattr(cli, "make_session", lambda settings: make_session(fixture_server)[0])
    yield tmp_path
    get_settings.cache_clear()


def test_pipeline_on_fixtures(data_dir):
    runner = CliRunner()
    for cmd in ("crawl", "parse", "stats"):
        result = runner.invoke(cli.app, [cmd])
        assert result.exit_code == 0, (cmd, result.output)

    stats = json.loads((data_dir / "tenant_b" / "stats.json").read_text())
    assert stats["docs_by_source"]["RBI"] > 0
    assert stats["missing_must_have"] == []
    metas = TenantStore(data_dir, "tenant_b").load_documents()
    by_id = {m.doc_id: m for m in metas}
    assert {"rbi_2025-26_100", "rbi_2025-26_101", "rbi_dpss_2025-26_141",
            "rbi_dpss_2025-26_141@2025-09-15"} <= set(by_id)  # review I-1: archive is the older one
    assert "November 11, 2026" in by_id["rbi_dpss_2025-26_141"].title
    assert len(by_id) == len(metas)  # review I-2: ids unique
    failed = {f["url"] for f in stats["parse_failures"]}
    for m in metas:
        if m.provenance != "metadata_only" and m.source_url not in failed:
            assert TenantStore(data_dir, "tenant_b").load_parsed(m.doc_id).ok


def test_crawl_without_contact_explains(tmp_path, monkeypatch):
    monkeypatch.setenv("OPSPILOT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OPSPILOT_CRAWLER__CONTACT", "")
    get_settings.cache_clear()
    result = CliRunner().invoke(cli.app, ["crawl"])
    get_settings.cache_clear()
    assert result.exit_code == 2 and "OPSPILOT_CRAWLER__CONTACT" in result.output


def test_npci_crawl_is_refused_with_reason(data_dir):
    result = CliRunner().invoke(cli.app, ["crawl", "--issuer", "npci"])
    assert result.exit_code == 1 and "robots.txt" in result.output


def test_parse_records_bad_files_and_continues(data_dir):  # review I-5
    from opspilot.ingest.manifest import Manifest

    runner = CliRunner()
    assert runner.invoke(cli.app, ["crawl"]).exit_code == 0
    by_path = {r.local_path: r for r in Manifest(data_dir / "tenant_b" / "manifest.parquet").records()}
    records = list(by_path.values())  # identical fixture pages share one content-addressed file
    (data_dir / "tenant_b" / records[0].local_path).unlink()                       # e.g. fresh clone, no raw/
    (data_dir / "tenant_b" / records[1].local_path).write_bytes(b"\x00garbage")     # unreadable content
    result = runner.invoke(cli.app, ["parse"])
    assert result.exit_code == 0, result.output
    reasons = {f["url"]: f["reason"] for f in json.loads((data_dir / "tenant_b" / "parse_failures.json").read_text())}
    assert reasons[records[0].url] == "missing_raw"
    assert records[1].url in reasons
    assert TenantStore(data_dir, "tenant_b").load_documents()  # the rest still parsed
