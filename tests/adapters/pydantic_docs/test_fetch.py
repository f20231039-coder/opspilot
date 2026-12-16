from datetime import date

from pydantic_fixture_repo import make_repo, sources_for

from opspilot.common.config import Settings
from opspilot.ingest.adapter import FetchContext
from opspilot.ingest.adapters.pydantic_docs.adapter import PydanticDocsAdapter
from opspilot.ingest.manifest import Manifest


def setup(tmp_path, refresh=False):
    sources = sources_for(make_repo(tmp_path / "src"))
    adapter = PydanticDocsAdapter("tenant_a", sources)
    ctx = FetchContext(data_dir=tmp_path / "data", tenant="tenant_a", settings=Settings(data_dir=tmp_path / "data"),
                       refresh=refresh)
    return adapter, ctx


def test_clones_each_version_by_tag(tmp_path):
    adapter, ctx = setup(tmp_path)
    report = adapter.fetch(ctx)
    assert report.fetched == 2 and not report.failed
    raw = ctx.store.raw_dir("pydantic_docs")
    assert (raw / "1.10" / "docs" / "usage" / "validators.md").exists()
    assert (raw / "2.x" / "docs" / "migration.md").exists()
    assert not (raw / "2.x" / "docs" / "usage").exists()  # the v2 tag, not the v1 tree
    rows = {r.version_label: r for r in Manifest(ctx.store.manifest_path).records()}
    assert set(rows) == {"1.10", "2.x"}
    assert rows["2.x"].url.endswith("@v2.0.0") and len(rows["2.x"].sha256) == 40  # commit sha
    assert rows["1.10"].local_path == "raw/pydantic_docs/1.10" and rows["1.10"].tenant == "tenant_a"


def test_second_fetch_is_a_no_op(tmp_path):
    adapter, ctx = setup(tmp_path)
    adapter.fetch(ctx)
    again = adapter.fetch(ctx)
    assert again.fetched == 0 and again.skipped == 2
    assert len(Manifest(ctx.store.manifest_path).records()) == 2


def test_calendar_comes_from_tag_commit_dates(tmp_path):
    adapter, ctx = setup(tmp_path)
    adapter.fetch(ctx)
    cal = adapter.calendar(ctx)
    assert cal.resolve("1.10") == date(2022, 8, 30) and cal.resolve("v2.x") == date(2023, 6, 30)


def test_unknown_tag_is_reported_not_raised(tmp_path):
    adapter, ctx = setup(tmp_path)
    adapter.sources["versions"].append({"label": "9.9", "tag": "v9.9.9"})
    report = adapter.fetch(ctx)
    assert report.fetched == 2 and len(report.failed) == 1 and "v9.9.9" in report.failed[0][0]
