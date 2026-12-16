from datetime import date

import pytest
from helpers import make_doc
from rbi_fixture_server import fixture_session

from opspilot.common.config import CrawlerSettings, Settings
from opspilot.ingest.adapter import FetchContext, SourceAdapter
from opspilot.ingest.adapters.rbi_slice.adapter import RbiAdapter, load_sources
from opspilot.ingest.polite_session import MissingContact

FETCHED = date(2026, 12, 15)


def adapter(**kw):
    return RbiAdapter("tenant_b", load_sources()["rbi"], session_factory=fixture_session,
                      today=lambda: FETCHED, **kw)


def ctx(tmp_path, refresh=False):
    settings = Settings(data_dir=tmp_path, crawler=CrawlerSettings(contact="crawler@example.org"))
    return FetchContext(data_dir=tmp_path, tenant="tenant_b", settings=settings, refresh=refresh)


def test_is_a_source_adapter():
    assert isinstance(adapter(), SourceAdapter)
    assert adapter().name == "rbi_slice" and adapter().tenant == "tenant_b"


def test_fetch_stores_pages_and_the_withdrawn_list(tmp_path):
    a, c = adapter(), ctx(tmp_path)
    report = a.fetch(c)
    assert report.fetched > 0 and not report.failed
    lists = c.store.raw_dir("rbi_slice") / "official_lists"
    assert (lists / "withdrawn_dor.html").exists()
    assert '"fetched_on": "2026-12-15"' in (lists / "withdrawn_dor.json").read_text()
    again = a.fetch(c)
    assert again.fetched == 0  # resumable: pages and the list are not fetched twice


def test_documents_and_edges_carry_the_tenant(tmp_path):
    a, c = adapter(), ctx(tmp_path)
    a.fetch(c)
    pairs = list(a.documents(c))
    docs = [d for d, _ in pairs]
    assert docs and {d.tenant for d in docs} == {"tenant_b"} and {d.source for d in docs} == {"RBI"}
    edges = a.edges(c, docs, {d.doc_id: p for d, p in pairs})
    assert edges and {e.tenant for e in edges} == {"tenant_b"}
    assert any(e.source_doc == "rbi_withdrawn_list_dor" and e.observed_date == FETCHED for e in edges)


def test_scope_keeps_in_scope_topics_and_must_haves():
    a = adapter()
    assert a.in_scope(make_doc(topics=["kyc"], refs=["RBI/X/1"]))
    assert a.in_scope(make_doc(topics=[], refs=["RBI/2025-26/100"]))  # must-have
    assert not a.in_scope(make_doc(topics=["security_auth"], refs=["RBI/2024-25/9"]))


def test_missing_contact_is_raised_before_any_request(tmp_path):
    a = RbiAdapter("tenant_b", load_sources()["rbi"])
    settings = Settings(data_dir=tmp_path, crawler=CrawlerSettings(contact=""))
    with pytest.raises(MissingContact):
        a.fetch(FetchContext(data_dir=tmp_path, tenant="tenant_b", settings=settings))


def test_calendar_and_naming(tmp_path):
    a, c = adapter(), ctx(tmp_path)
    assert a.calendar(c).tenant == "tenant_b" and a.calendar(c).resolve("2025-11-28") == date(2025, 11, 28)
    assert type(a.naming(c)).__name__ == "RbiNaming"
