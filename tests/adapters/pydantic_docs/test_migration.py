from helpers import FIXTURES, make_doc

from opspilot.ingest.adapters.pydantic_docs.migration import (
    changes_to_edges,
    extract_changes,
    symbol_pages,
)
from opspilot.ingest.parse.blocks import ParsedDoc, build_blocks
from opspilot.ingest.parse.markdown_parser import parse_markdown

GUIDE = "pyd_2.x_migration"


def changes():
    text = (FIXTURES / "pydantic" / "migration_excerpt.md").read_text(encoding="utf-8")
    return extract_changes(parse_markdown(text), doc_id=GUIDE, tenant="tenant_a")


def by_old(old):
    return [c for c in changes() if c.old_symbol == old]


def test_table_rows_are_renames():
    [dict_change] = by_old("dict")
    assert (dict_change.new_symbol, dict_change.change, dict_change.version) == ("model_dump", "renamed", "2.0")
    assert dict_change.source_doc == GUIDE and dict_change.tenant == "tenant_a"
    assert "`dict()`" in dict_change.evidence
    assert by_old("pydantic.BaseSettings")[0].new_symbol == "pydantic_settings.BaseSettings"  # link text kept
    assert by_old("pydantic.PyObject")[0].new_symbol == "pydantic.ImportString"
    from opspilot.ingest.adapters.pydantic_docs.migration import symbol

    assert symbol("`.dict()`") == "dict" and symbol("`@validator`") == "validator"
    assert symbol("`None | bytes`") is None and symbol("`model_.*`") is None


def test_validator_deprecated_with_replacement():
    [validator] = by_old("validator")
    assert (validator.new_symbol, validator.change) == ("field_validator", "deprecated")
    [root] = by_old("root_validator")
    assert (root.new_symbol, root.change) == ("model_validator", "deprecated")


def test_renamed_heading():
    [change] = by_old("validate_arguments")
    assert (change.new_symbol, change.change) == ("validate_call", "renamed")


def test_deprecated_table_section():
    [change] = by_old("pydantic.tools.parse_obj_as")
    assert (change.new_symbol, change.change) == ("pydantic.deprecated.tools.parse_obj_as", "deprecated")


def test_removed_items_skip_alias_notes():
    removed = {c.old_symbol for c in changes() if c.change == "removed"}
    assert removed == {"pydantic.ConstrainedInt", "pydantic.NoneBytes", "pydantic.create_model_from_namedtuple"}


def test_no_longer_is_a_behaviour_change():
    [change] = by_old("TypeError")
    assert change.change == "behaviour" and change.new_symbol is None


def test_prose_without_change_verbs_ignored():
    olds = {c.old_symbol for c in changes()}
    assert not olds & {"BaseModel", "model_.*", "pydantic.BaseModel"}
    assert len(changes()) == len({(c.old_symbol, c.change) for c in changes()})  # no duplicates


def test_symbol_pages_and_edges_target_v1_pages_mentioning_the_symbol():
    v1 = make_doc(doc_id="pyd_1.10_usage_validators", tenant="tenant_a", version="1.10", kind="doc_page", refs=[])
    other = make_doc(doc_id="pyd_1.10_usage_models", tenant="tenant_a", version="1.10", kind="doc_page", refs=[])
    v2 = make_doc(doc_id="pyd_2.x_concepts_validators", tenant="tenant_a", version="2.x", kind="doc_page", refs=[])

    def page(text):
        return ParsedDoc(source_sha256="x", title="t", ok=True, failure_reason=None, used_ocr=False,
                         blocks=build_blocks([("text", text, None)]))

    pages = symbol_pages([v1, other, v2], {v1.doc_id: page("Use the `@validator` decorator."),
                                           other.doc_id: page("Call `.dict()` to export."),
                                           v2.doc_id: page("Use `@field_validator`.")}, version="1.10")
    assert pages["validator"] == ["pyd_1.10_usage_validators"] and "field_validator" not in pages
    edges = changes_to_edges(changes(), pages)
    by_target = {(e.target_doc, e.type) for e in edges}
    assert ("pyd_1.10_usage_validators", "deprecated_in") in by_target
    assert ("pyd_1.10_usage_models", "renamed_to") in by_target
    assert all(e.source_doc == GUIDE and e.effective_version == "2.0" and e.method == "official_list"
               and e.confidence == 1.0 and e.tenant == "tenant_a" for e in edges)
    assert not any(e.type == "references" for e in edges)  # behaviour changes make no edges


def _page(text, kind="text"):
    return ParsedDoc(source_sha256="x", title="t", ok=True, failure_reason=None, used_ocr=False,
                     blocks=build_blocks([(kind, text, None)]))


def test_method_renames_only_target_pages_that_call_the_method():
    calls = make_doc(doc_id="pyd_1.10_usage_exporting_models", tenant="tenant_a", version="1.10", kind="doc_page", refs=[])
    typed = make_doc(doc_id="pyd_1.10_usage_types", tenant="tenant_a", version="1.10", kind="doc_page", refs=[])
    pages = symbol_pages([calls, typed], {calls.doc_id: _page("m = Model()\nprint(m.dict(include={'a'}))", "code"),
                                          typed.doc_id: _page("Fields can be a `dict` or `list`.")}, version="1.10")
    targets = {e.target_doc for e in changes_to_edges(by_old("dict"), pages)}
    assert targets == {calls.doc_id}


def test_symbol_pages_only_read_docs_pages():
    notes = make_doc(doc_id="pyd_release_1.10", tenant="tenant_a", version="1.10", kind="release_note", refs=[])
    pages = symbol_pages([notes], {notes.doc_id: _page("Deprecate `validator`.")}, version="1.10")
    assert pages == {}
