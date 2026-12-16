from datetime import date

import httpx
from crawl_helpers import make_session
from helpers import FIXTURES

from opspilot.ingest.adapters.rbi_slice.crawler import (
    crawl_rbi,
    decode_html,
    parse_circular_page,
    parse_md_listing,
    parse_previous_versions,
    topic_of,
)
from opspilot.ingest.corpus import TenantStore
from opspilot.ingest.manifest import Manifest

FIX = FIXTURES / "rbi"
BASE = "https://www.rbi.org.in/Scripts/BS_ViewMasterDirections.aspx?did=344"
TOPICS = {
    "kyc": ["know your customer", "kyc"],
    "ppi": ["prepaid payment instrument", "ppi"],
    "payment_aggregator": ["payment aggregator"],
}


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def test_decode_html_falls_back_to_cp1252():
    assert decode_html("Digital Payments – E-mandate".encode("cp1252")) == "Digital Payments – E-mandate"
    assert decode_html("नमस्ते".encode()) == "नमस्ते"


def test_md_listing_has_payments_directions():
    items = parse_md_listing(fixture("md_did344.html"), BASE)
    titles = [i.title for i in items]
    assert any("Payment Aggregator" in t for t in titles)
    assert any("Prepaid Payment Instruments" in t for t in titles)
    assert all(i.url and i.url.startswith("https://www.rbi.org.in/Scripts/") for i in items)


def test_md_listing_dates_come_from_header_rows():
    pa = next(i for i in parse_md_listing(fixture("md_did344.html"), BASE)
              if "Payment Aggregator (PA)" in i.title)
    assert pa.listed_date == date(2025, 9, 15)
    assert pa.url.endswith("BS_ViewMasDirections.aspx?id=12896")


def test_topic_of():
    assert topic_of("Master Directions on Prepaid Payment Instruments (PPIs)", TOPICS) == ["ppi"]
    assert topic_of("Compliance with Know Your Customer (KYC) norms", TOPICS) == ["kyc"]
    assert topic_of("Foreign Exchange Management (Export of Goods)", TOPICS) == []
    assert topic_of("Shipping and other topics", TOPICS) == []  # 'ppi' only as a whole word


def test_circular_page_100():
    p = parse_circular_page(fixture("circ_13170.html"), "https://www.rbi.org.in/Scripts/x")
    assert p.title == "Consolidation of Regulations – Withdrawal of circulars"
    assert p.ref_hint == "RBI/2025-26/100"
    assert p.pdf_url and p.pdf_url.startswith("https://rbidocs.rbi.org.in/")
    assert "9445 circulars" in p.text


def test_md_page_has_previous_versions_link():
    p = parse_circular_page(fixture("md_12896.html"), "https://www.rbi.org.in/Scripts/x")
    assert p.ref_hint == "RBI/DPSS/2025-26/141"
    assert p.previous_versions_url == "https://www.rbi.org.in/Scripts/NotificationPreVersion.aspx?id=12896"


def test_previous_versions_listing():
    versions = parse_previous_versions(fixture("prev_12896.html"), "https://www.rbi.org.in/Scripts/x")
    assert versions == [("Updated as on Sep 15, 2025",
                         "https://www.rbi.org.in/Scripts/NotificationPreVersion.aspx?id=12896&Histid=361")]


def _fixture_server(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if "BS_ViewMasterDirections.aspx" in url:
        return httpx.Response(200, text=fixture("md_did344.html"))
    if "Histid=" in url:
        return httpx.Response(200, text=fixture("hist_12896_361.html"))
    if "NotificationPreVersion.aspx" in url:
        return httpx.Response(200, text=fixture("prev_12896.html"))
    if "Id=13171" in url:
        return httpx.Response(200, text=fixture("circ_13171.html"))
    return httpx.Response(200, text=fixture("md_12896.html"))  # every MD detail page


SOURCES = {
    "base_url": "https://www.rbi.org.in",
    "allowed_hosts": ["www.rbi.org.in", "rbi.org.in"],
    "master_directions": {"url": "https://www.rbi.org.in/Scripts/BS_ViewMasterDirections.aspx", "did": 344},
    "must_have": {"RBI/2025-26/101": "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=13171&Mode=0"},
    "topics": TOPICS,
}


def test_crawl_stores_pages_and_is_resumable(tmp_path):
    session, _, _ = make_session(_fixture_server)
    manifest = Manifest(tmp_path / "manifest.parquet")
    first = crawl_rbi(session, manifest, SOURCES, store=TenantStore(tmp_path, "tenant_b"))
    assert first.fetched > 0 and not first.failed
    titles = [r.title for r in manifest.records()]
    assert "Compliance with Know Your Customer (KYC) norms" in titles  # must-have fetched
    # review I-5: paths are POSIX and relative to the tenant root, so the manifest is portable
    root = tmp_path / "tenant_b"
    assert all(r.local_path.startswith("raw/rbi_slice/") and "\\" not in r.local_path
               and (root / r.local_path).exists() and r.tenant == "tenant_b" and r.adapter == "rbi_slice"
               for r in manifest.records())

    rows = len(manifest.records())
    second = crawl_rbi(session, manifest, SOURCES, store=TenantStore(tmp_path, "tenant_b"))
    assert second.fetched == 0 and second.skipped > 0
    assert len(manifest.records()) == rows


def test_crawl_rejects_other_hosts(tmp_path):
    session, _, seen = make_session(_fixture_server)
    sources = dict(SOURCES, must_have={"X": "https://example.com/fake.html"})
    report = crawl_rbi(session, Manifest(tmp_path / "m.parquet"), sources, store=TenantStore(tmp_path, "tenant_b"))
    assert ("https://example.com/fake.html", "host not allowed") in report.failed
    assert not any(r.url.host == "example.com" for r in seen)


def test_archived_versions_keep_their_version_label(tmp_path):
    session, _, _ = make_session(_fixture_server)
    manifest = Manifest(tmp_path / "manifest.parquet")
    crawl_rbi(session, manifest, SOURCES, store=TenantStore(tmp_path, "tenant_b"))
    archived = manifest.latest("https://www.rbi.org.in/Scripts/NotificationPreVersion.aspx?id=12896&Histid=361")
    assert archived.version_label == "Updated as on Sep 15, 2025"
    live = manifest.latest("https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12896")
    assert live.version_label is None


class Interrupted(Exception):
    pass


def test_interrupted_crawl_keeps_completed_rows(tmp_path):  # review I-3a
    calls = {"n": 0}

    def flaky(request):
        if "robots.txt" not in str(request.url) and "Scripts/BS_ViewMasDirections" in str(request.url):
            calls["n"] += 1
            if calls["n"] == 4:
                raise Interrupted()  # not an httpx error: e.g. Ctrl-C
        return _fixture_server(request)

    session, _, _ = make_session(flaky)
    path = tmp_path / "manifest.parquet"
    try:
        crawl_rbi(session, Manifest(path), SOURCES, store=TenantStore(tmp_path, "tenant_b"))
    except Interrupted:
        pass
    assert len(Manifest(path).records()) >= 3  # pages fetched before the interruption survive


def test_resume_discovers_versions_missed_last_time(tmp_path):  # review I-3b
    def versions_down(request):
        if "NotificationPreVersion.aspx" in str(request.url) and "Histid" not in str(request.url):
            return httpx.Response(503)
        return _fixture_server(request)

    manifest = Manifest(tmp_path / "manifest.parquet")
    crawl_rbi(make_session(versions_down, max_retries=0)[0], manifest, SOURCES, store=TenantStore(tmp_path, "tenant_b"))
    assert not any("Histid" in r.url for r in manifest.records())

    crawl_rbi(make_session(_fixture_server)[0], manifest, SOURCES, store=TenantStore(tmp_path, "tenant_b"))
    assert any("Histid=361" in r.url for r in manifest.records())


def test_refresh_refetches_master_directions_and_keeps_old_version(tmp_path):  # review I-7
    manifest = Manifest(tmp_path / "manifest.parquet")
    crawl_rbi(make_session(_fixture_server)[0], manifest, SOURCES, store=TenantStore(tmp_path, "tenant_b"))
    pa = "https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12896"

    def updated(request):
        resp = _fixture_server(request)
        if str(request.url) == pa:
            return httpx.Response(200, content=resp.content + b"<!-- updated in place -->")
        return resp

    crawl_rbi(make_session(updated)[0], manifest, SOURCES, store=TenantStore(tmp_path, "tenant_b"))
    assert len(manifest.versions(pa)) == 1  # plain resume does not re-fetch
    report = crawl_rbi(make_session(updated)[0], manifest, SOURCES, store=TenantStore(tmp_path, "tenant_b"), refresh=True)
    assert len(manifest.versions(pa)) == 2 and report.fetched >= 1
    archived = "https://www.rbi.org.in/Scripts/NotificationPreVersion.aspx?id=12896&Histid=361"
    assert len(manifest.versions(archived)) == 1  # archived versions never change: not re-fetched
