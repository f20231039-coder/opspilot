from datetime import date

from pydantic_fixture_repo import make_repo, sources_for

from opspilot.common.config import Settings
from opspilot.ingest.adapter import FetchContext, SourceAdapter
from opspilot.ingest.adapters.pydantic_docs.adapter import PydanticDocsAdapter


def fetched(tmp_path):
    adapter = PydanticDocsAdapter("tenant_a", sources_for(make_repo(tmp_path / "src")))
    ctx = FetchContext(data_dir=tmp_path / "data", tenant="tenant_a", settings=Settings(data_dir=tmp_path / "data"))
    adapter.fetch(ctx)
    return adapter, ctx


def test_is_a_source_adapter():
    assert isinstance(PydanticDocsAdapter("tenant_a", sources_for("x")), SourceAdapter)


def test_one_document_per_page_per_version(tmp_path):
    adapter, ctx = fetched(tmp_path)
    docs = {d.doc_id: (d, p) for d, p in adapter.documents(ctx) if d.kind != "release_note"}
    assert set(docs) == {
        "pyd_1.10_index", "pyd_1.10_usage_validators", "pyd_1.10_usage_models",
        "pyd_2.x_index", "pyd_2.x_concepts_validators", "pyd_2.x_concepts_models", "pyd_2.x_migration",
        "pyd_2.x_api_config",
    }
    doc, parsed = docs["pyd_1.10_usage_validators"]
    assert (doc.tenant, doc.source, doc.kind, doc.version) == ("tenant_a", "Pydantic", "doc_page", "1.10")
    assert doc.title == "Validators" and doc.topics == ["usage"] and doc.issue_date == date(2022, 8, 30)
    assert parsed.anchors == "section" and any(b.anchor == "pre-and-per-item-validators" for b in parsed.blocks)
    assert docs["pyd_2.x_index"][0].topics == ["overview"]


def test_migration_page_classified(tmp_path):
    adapter, ctx = fetched(tmp_path)
    docs = {d.doc_id: d for d, _ in adapter.documents(ctx)}
    assert docs["pyd_2.x_migration"].kind == "migration_guide"
    assert docs["pyd_2.x_migration"].title == "Migration Guide"  # its H1
    assert sum(d.kind == "migration_guide" for d in docs.values()) == 1


def test_title_falls_back_to_a_readable_page_name():
    from opspilot.ingest.adapters.pydantic_docs.documents import fallback_title

    assert fallback_title("concepts/json_schema.md") == "Json schema"
    assert fallback_title("migration.md") == "Migration"


def test_urls_point_at_the_tag(tmp_path):
    adapter, ctx = fetched(tmp_path)
    docs = {d.doc_id: d for d, _ in adapter.documents(ctx)}
    assert docs["pyd_2.x_concepts_models"].source_url == \
        "https://github.com/pydantic/pydantic/blob/v2.0.0/docs/concepts/models.md"
    assert docs["pyd_1.10_index"].attrs == {"path": "index.md", "tag": "v1.10.0"}


def test_ids_stable_and_unique_across_runs(tmp_path):
    adapter, ctx = fetched(tmp_path)
    first = [d.doc_id for d, _ in adapter.documents(ctx)]
    second = [d.doc_id for d, _ in adapter.documents(ctx)]
    assert first == second and len(first) == len(set(first))


def test_empty_page_is_a_parse_failure_not_a_document(tmp_path):
    adapter, ctx = fetched(tmp_path)
    (ctx.store.raw_dir("pydantic_docs") / "2.x" / "docs" / "empty.md").write_text("---\ntitle: x\n---\n", encoding="utf-8")
    ids = [d.doc_id for d, _ in adapter.documents(ctx)]
    assert "pyd_2.x_empty" not in ids
    assert any(f["reason"] == "no_text" and f["title"].endswith("empty.md") for f in ctx.failures)


def test_adapter_changes_and_edges_from_the_migration_guide(tmp_path):
    adapter, ctx = fetched(tmp_path)
    pairs = list(adapter.documents(ctx))
    docs, parsed = [d for d, _ in pairs], {d.doc_id: p for d, p in pairs}
    changes = {(c.old_symbol, c.new_symbol, c.change) for c in adapter.changes(ctx, docs, parsed)}
    assert ("validator", "field_validator", "renamed") in changes and ("dict", "model_dump", "renamed") in changes
    edges = {(e.target_doc, e.type) for e in adapter.edges(ctx, docs, parsed)}
    assert ("pyd_1.10_usage_validators", "renamed_to") in edges
    assert ("pyd_1.10_usage_models", "renamed_to") in edges  # `.dict()` is mentioned there
    assert not any(c[0] == "orm_mode" for c in changes)  # config settings: off unless setting_changes is on


def test_setting_changes_join_the_change_index_only_when_switched_on(tmp_path):
    adapter, ctx = fetched(tmp_path)
    adapter.sources = {**adapter.sources, "setting_changes": True}
    pairs = list(adapter.documents(ctx))
    docs, parsed = [d for d, _ in pairs], {d.doc_id: p for d, p in pairs}
    changes = {(c.old_symbol, c.new_symbol, c.change) for c in adapter.changes(ctx, docs, parsed)}
    assert ("orm_mode", "from_attributes", "renamed") in changes  # history notes only, never page edges
    assert not any("orm_mode" in e.evidence_text for e in adapter.edges(ctx, docs, parsed))


def test_pages_date_from_the_series_start_and_release_notes_included(tmp_path):
    adapter, ctx = fetched(tmp_path)
    docs = {d.doc_id: d for d, _ in adapter.documents(ctx)}
    assert docs["pyd_2.x_index"].issue_date == date(2023, 6, 30)   # v2.0 in HISTORY.md
    assert docs["pyd_1.10_index"].issue_date == date(2022, 8, 30)
    assert docs["pyd_release_2.0"].kind == "release_note" and docs["pyd_release_1.10"].version == "1.10"
    cal = adapter.calendar(ctx)
    assert cal.resolve("2.0") == date(2023, 6, 30) and cal.resolve("1.10.0") == date(2022, 8, 30)


def test_release_history_merges_every_checkout(tmp_path):
    adapter, ctx = fetched(tmp_path)
    v1_history = ctx.store.raw_dir("pydantic_docs") / "1.10" / "HISTORY.md"
    v1_history.write_text("## v1.10.1 (2022-09-01)\n\n* v1-only patch\n\n" + v1_history.read_text(encoding="utf-8"),
                          encoding="utf-8")
    assert adapter.calendar(ctx).resolve("1.10.1") == date(2022, 9, 1)
    assert [r.version for r in adapter.releases(ctx)].count("1.10.0") == 1


def test_dot_files_are_snippets_not_pages(tmp_path):
    adapter, ctx = fetched(tmp_path)
    (ctx.store.raw_dir("pydantic_docs") / "2.x" / "docs" / ".benchmarks_table.md").write_text("| a |\n", encoding="utf-8")
    assert not any(d.attrs["path"].startswith(".") for d, _ in adapter.documents(ctx) if d.kind != "release_note")


def test_curated_page_moves_come_from_sources(tmp_path):
    adapter, ctx = fetched(tmp_path)
    adapter.sources["page_moves"] = {"usage/models.md": "concepts/validators.md"}
    pairs = list(adapter.documents(ctx))
    edges = adapter.edges(ctx, [d for d, _ in pairs], {d.doc_id: p for d, p in pairs})
    sup = {e.target_doc: e.source_doc for e in edges if e.type == "supersedes"}
    assert sup["pyd_1.10_usage_models"] == "pyd_2.x_concepts_validators"


def test_v1_example_includes_are_inlined_as_code(tmp_path):
    from opspilot.ingest.adapters.pydantic_docs.documents import inline_includes

    docs = tmp_path / "docs"
    (docs / "examples").mkdir(parents=True)
    (docs / "examples" / "validators_simple.py").write_text("@validator('name')\ndef check(cls, v):\n    return v\n",
                                                             encoding="utf-8")
    (docs / "usage").mkdir()
    (docs / "usage" / "snippet.md").write_text("Shared *note*.\n", encoding="utf-8")
    text = ("# Validators\n\n{!.tmp_examples/validators_simple.md!}\n\n{!usage/snippet.md!}\n\n"
            "{!.changelog.md!}\n\n{!.tmp_examples/missing.md!}\n")
    out = inline_includes(text, docs)
    assert "```py\n@validator('name')\ndef check(cls, v):\n    return v\n```" in out
    assert "Shared *note*." in out
    assert "{!" not in out  # unresolvable includes (generated changelog, missing files) are dropped


def test_api_reference_stubs_are_rendered_from_the_source_at_the_tag(tmp_path):
    adapter, ctx = fetched(tmp_path)
    docs = {d.doc_id: p for d, p in adapter.documents(ctx)}
    text = "\n".join(b.text for b in docs["pyd_2.x_api_config"].blocks)
    assert "ConfigDict" in text and "Whether strict validation is applied" in text and ":::" not in text


def test_api_stubs_that_cannot_be_rendered_are_excluded_and_reported(tmp_path):
    adapter, ctx = fetched(tmp_path)
    assert "pyd_2.x_api_gone" not in {d.doc_id for d, _ in adapter.documents(ctx)}
    assert any("api/gone.md" in f["title"] and "render" in f["reason"] for f in ctx.failures)


def test_existing_checkouts_gain_the_source_folder(tmp_path):
    from opspilot.ingest.adapters.pydantic_docs.fetch import clone_tag

    repo = make_repo(tmp_path / "src")
    dest = tmp_path / "co"
    clone_tag(repo, "v2.0.0", dest)                       # docs only, as older runs cloned
    assert not (dest / "pydantic").exists()
    clone_tag(repo, "v2.0.0", dest, extra_dirs=["pydantic"])
    assert (dest / "pydantic" / "config.py").exists()
