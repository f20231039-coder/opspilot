from datetime import date

from pydantic_fixture_repo import make_repo, sources_for

from opspilot.common.config import Settings
from opspilot.ingest.adapter import FetchContext
from opspilot.ingest.adapters.pydantic_docs.adapter import PydanticDocsAdapter
from opspilot.knowledge.version_graph.graph import VersionGraph


def test_graph_from_the_fixture_repo(tmp_path):
    adapter = PydanticDocsAdapter("tenant_a", sources_for(make_repo(tmp_path / "src")))
    ctx = FetchContext(data_dir=tmp_path / "data", tenant="tenant_a", settings=Settings(data_dir=tmp_path / "data"))
    adapter.fetch(ctx)
    pairs = list(adapter.documents(ctx))
    docs, parsed = [d for d, _ in pairs], {d.doc_id: p for d, p in pairs}
    cal = adapter.calendar(ctx)
    graph = VersionGraph.build(docs, adapter.edges(ctx, docs, parsed), cal, naming=adapter.naming(ctx))
    v1 = "pyd_1.10_usage_validators"
    assert graph.is_valid(v1, cal.resolve("1.10")) and not graph.is_valid(v1, cal.resolve("2.0"))
    # the v2 page supersedes it; the migration guide states the rename (renamed_to also replaces)
    assert graph.replacements(v1, cal.resolve("2.0")) == ["pyd_2.x_concepts_validators", "pyd_2.x_migration"]
    assert graph.validity("pyd_2.x_concepts_validators")[:2] == (date(2023, 6, 30), None)
    assert graph.is_valid("pyd_1.10_index", date(2022, 9, 1)) and not graph.is_valid("pyd_1.10_index", date(2023, 7, 1))
    assert not graph.unresolved()
