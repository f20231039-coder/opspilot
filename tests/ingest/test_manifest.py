from datetime import UTC, datetime

from opspilot.ingest.manifest import FetchRecord, Manifest

T1 = datetime(2026, 12, 1, tzinfo=UTC)
T2 = datetime(2026, 12, 10, tzinfo=UTC)


def rec(url="u", sha="a", fetched_at=T1) -> FetchRecord:
    return FetchRecord(url=url, final_url=url, fetched_at=fetched_at, sha256=sha,
                       content_type="application/pdf", local_path=f"raw/rbi_slice/{sha}.pdf",
                       tenant="tenant_b", adapter="rbi_slice", source_page="p", provenance="official", http_status=200,
                       title="t")


def test_add_and_reload(tmp_path):
    m = Manifest(tmp_path / "manifest.parquet")
    assert m.add(rec(url="u", sha="a"))
    m.save()
    reloaded = Manifest(tmp_path / "manifest.parquet").latest("u")
    assert reloaded.sha256 == "a" and reloaded.fetched_at == T1
    assert reloaded.tenant == "tenant_b" and reloaded.adapter == "rbi_slice"


def test_identical_refetch_is_noop(tmp_path):
    m = Manifest(tmp_path / "m.parquet")
    m.add(rec(url="u", sha="a"))
    assert m.add(rec(url="u", sha="a", fetched_at=T2)) is False
    assert len(m.records()) == 1


def test_same_url_new_hash_keeps_both(tmp_path):  # Review Focus 2
    m = Manifest(tmp_path / "m.parquet")
    m.add(rec(url="u", sha="a", fetched_at=T1))
    m.add(rec(url="u", sha="b", fetched_at=T2))
    assert [r.sha256 for r in m.versions("u")] == ["a", "b"]
    assert m.latest("u").sha256 == "b"


def test_latest_unknown_url_is_none(tmp_path):
    assert Manifest(tmp_path / "m.parquet").latest("nope") is None


def test_empty_manifest_saves_and_loads(tmp_path):
    Manifest(tmp_path / "m.parquet").save()
    assert Manifest(tmp_path / "m.parquet").records() == []
