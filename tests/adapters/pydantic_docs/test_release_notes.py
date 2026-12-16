from datetime import date

import pytest
from helpers import FIXTURES, make_doc

from opspilot.ingest.adapters.pydantic_docs.release_notes import (
    calendar_from,
    parse_history,
    release_edges,
    release_note_documents,
    series_start,
)

TEXT = (FIXTURES / "pydantic" / "history_excerpt.md").read_text(encoding="utf-8")


def releases():
    return parse_history(TEXT)


def test_heading_formats_and_items():
    rs = {r.version: r for r in releases()}
    assert set(rs) == {"2.14.4", "2.14.0", "2.14.0b1", "2.1.0", "2.0", "2.0b3", "1.10.2", "1.10.0"}
    assert rs["2.0"].date == date(2023, 6, 30)
    assert len(rs["2.14.0"].items) == 2 and rs["2.14.0"].items[0].startswith("Deprecate `pydantic.v1.parse_raw_as`")
    assert "use `pydantic.deprecated.decorator.validate_arguments`" in rs["2.1.0"].items[0]  # continuation joined
    assert rs["2.0"].prerelease is False and rs["2.0b3"].prerelease is True


def test_calendar_labels():
    cal = calendar_from(releases(), tenant="tenant_a")
    assert cal.resolve("v2.0") == cal.resolve("2.0") == date(2023, 6, 30)
    assert cal.resolve("1.10") == date(2022, 8, 30)            # minor -> its first stable release
    assert cal.resolve("2.14") == date(2026, 10, 8)            # not the beta
    assert cal.resolve("2.x") == date(2026, 11, 19)            # series -> its latest stable release
    assert cal.resolve("1.10.2") == date(2022, 9, 5)           # exact versions too
    with pytest.raises(ValueError, match="unknown version '2.0b3'"):
        cal.resolve("2.0b3")                                   # pre-releases are not as_of labels
    with pytest.raises(ValueError, match="unknown version 'v3'"):
        cal.resolve("v3")


def test_series_start():
    assert series_start("2.x") == "2.0" and series_start("1.10") == "1.10" and series_start("2.14.4") == "2.14.4"


def test_one_release_note_document_per_minor():
    out = {d.doc_id: (d, p) for d, p in release_note_documents(releases(), tenant="tenant_a",
                                                                web_url="https://github.com/pydantic/pydantic",
                                                                tag="v2.14.4")}
    assert set(out) == {"pyd_release_2.14", "pyd_release_2.1", "pyd_release_2.0", "pyd_release_1.10"}
    doc, parsed = out["pyd_release_2.14"]
    assert (doc.kind, doc.version, doc.issue_date, doc.topics) == ("release_note", "2.14", date(2026, 10, 8),
                                                                 ["release_notes"])
    assert doc.source_url == "https://github.com/pydantic/pydantic/blob/v2.14.4/HISTORY.md"
    assert [b.text for b in parsed.blocks if b.kind == "heading"][:2] == ["Pydantic 2.14 release notes",
                                                                         "v2.14.4 (2026-11-19)"]


def test_release_edges_only_target_older_series_pages():
    v1 = make_doc(doc_id="pyd_1.10_usage_validation_decorator", tenant="tenant_a", version="1.10", refs=[])
    v2 = make_doc(doc_id="pyd_2.x_concepts_validation_decorator", tenant="tenant_a", version="2.x", refs=[])
    pages = {"validate_arguments": [v1.doc_id], "eval_type_backport": [v2.doc_id], "parse_raw_as": [v2.doc_id]}
    edges = release_edges(releases(), pages, docs=[v1, v2])
    got = {(e.source_doc, e.target_doc, e.type, e.effective_version) for e in edges}
    assert got == {("pyd_release_2.1", v1.doc_id, "removed_in", "2.1.0")}
    assert all(e.method == "regex" and e.confidence == 0.7 and e.tenant == "tenant_a" for e in edges)


def test_release_edges_deprecations_and_strict_remove_pattern():
    v1 = make_doc(doc_id="pyd_1.10_usage_models", tenant="tenant_a", version="1.10", refs=[])
    pages = {"parse_raw_as": [v1.doc_id], "eval_type_backport": [v1.doc_id], "__parameters__": [v1.doc_id]}
    got = {(e.type, e.effective_version) for e in release_edges(releases(), pages, docs=[v1])}
    assert ("deprecated_in", "2.14.0") in got
    assert ("removed_in", "2.14.0") not in got  # "Remove support for `x`" is not "Remove `x`"
    assert not any(v == "1.10.2" for _, v in got)  # a v1.10.x note never targets v1.10 pages


def test_dotted_name_fallback_needs_both_parts_on_the_page():
    v1a = make_doc(doc_id="pyd_1.10_usage_exporting_models", tenant="tenant_a", version="1.10", refs=[])
    v1b = make_doc(doc_id="pyd_1.10_usage_schema", tenant="tenant_a", version="1.10", refs=[])
    notes = parse_history("## v2.2.0 (2023-08-17)\n\n* Deprecate `Field.include` by @x in [#1](u)\n")
    pages = {"include": [v1a.doc_id, v1b.doc_id], "Field": [v1a.doc_id]}
    edges = release_edges(notes, pages, docs=[v1a, v1b])
    assert [e.target_doc for e in edges] == [v1a.doc_id]
