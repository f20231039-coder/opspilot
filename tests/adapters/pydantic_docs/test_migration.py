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


SETTINGS_EXCERPT = """# Migration guide

### Changes to `pydantic.Field`

The following properties have been removed from or changed in `Field`:

* `const`
* `min_items` (use `min_length` instead)
* `final` (use the [typing.Final][] type hint instead)

Field constraints are no longer automatically pushed down to the parameters of generics.

### Changes to config

* In Pydantic V2, to specify config on a model, you should set a class attribute called `model_config`.

* The following config settings have been removed:
    * `allow_mutation` \u2014 this has been removed. You should be able to use [`frozen`](api/config.md#frozen) equivalently.
    * `getter_dict` \u2014 `orm_mode` has been removed, and this implementation detail is no longer necessary.
    * `copy_on_model_validation`

* The following config settings have been renamed:
    * `allow_population_by_field_name` \u2192 `populate_by_name` (or `validate_by_name` starting in v2.11)
    * `orm_mode` \u2192 `from_attributes`

See the `ConfigDict` API reference for more details.
"""


def setting_changes():
    from opspilot.ingest.adapters.pydantic_docs.migration import extract_setting_changes

    return {(c.old_symbol, c.new_symbol, c.change)
            for c in extract_setting_changes(parse_markdown(SETTINGS_EXCERPT), doc_id=GUIDE, tenant="tenant_a")}


def test_config_settings_listed_as_removed_or_renamed_become_changes():
    found = setting_changes()
    assert {("allow_mutation", "frozen", "removed"), ("getter_dict", None, "removed"),
            ("copy_on_model_validation", None, "removed"),
            ("allow_population_by_field_name", "populate_by_name", "renamed"),
            ("orm_mode", "from_attributes", "renamed")} <= found


def test_field_properties_listed_as_removed_become_changes_with_their_replacement():
    found = setting_changes()
    assert {("const", None, "removed"), ("min_items", "min_length", "removed"), ("final", None, "removed")} <= found
    assert not any(old in ("model_config", "ConfigDict") for old, _, _ in found)  # prose bullets are not settings


def test_settings_are_not_api_changes_so_they_make_no_page_edges():
    """A setting is one line of a page: marking the whole v1 page removed or renamed would be too coarse."""
    assert extract_changes(parse_markdown(SETTINGS_EXCERPT), doc_id=GUIDE, tenant="tenant_a") == []


def test_a_removed_name_with_a_replacement_says_what_to_use():
    from opspilot.knowledge.resolve import change_note
    from opspilot.knowledge.version_graph.changes import ApiChange

    note = change_note(ApiChange(tenant="tenant_a", old_symbol="min_items", new_symbol="min_length", change="removed",
                                 version="2.0", evidence="e", source_doc=GUIDE))
    assert note == "`min_items` was removed in v2.0; use `min_length`"
