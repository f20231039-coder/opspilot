"""Generic version-graph semantics (software-docs style: versions, deprecations, renames)."""

from datetime import date

from helpers import make_doc

from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.graph import VersionGraph
from opspilot.knowledge.version_graph.raw_edges import RawEdge

CAL = VersionCalendar("tenant_a", {"1.10": date(2022, 8, 31), "2.0": date(2023, 6, 30)})
V2_DATE = date(2023, 6, 30)


def doc(doc_id, **kw):
    base = {"doc_id": doc_id, "tenant": "tenant_a", "source": "Pydantic", "kind": "doc_page",
            "refs": [], "issue_date": date(2022, 1, 1), "title": doc_id, "attrs": {}}
    base.update(kw)
    return make_doc(**base)


V1 = doc("v1_validators", title="Validators (v1)")
V2 = doc("v2_validators", issue_date=None, title="Validators")
GUIDE = doc("migration", kind="migration_guide", issue_date=V2_DATE)


def raw(**kw):
    base = {"tenant": "tenant_a", "source_doc": "migration", "effective_date": None,
            "evidence_text": "x", "method": "official_list", "confidence": 1.0}
    base.update(kw)
    return RawEdge(**base)


def test_deprecated_keeps_valid_but_flags_status():
    g = VersionGraph.build([V1, GUIDE], [raw(type="deprecated_in", target_doc=V1.doc_id, effective_version="2.0")], CAL)
    assert g.is_valid(V1.doc_id, date(2024, 1, 1))
    assert g.validity(V1.doc_id) == (date(2022, 1, 1), None, "deprecated")
    assert g.document(V1.doc_id).status_version == "2.0"


def test_removed_in_version_closes_at_release_date():
    g = VersionGraph.build([V1, GUIDE], [raw(type="removed_in", target_doc=V1.doc_id, effective_version="2.0")], CAL)
    assert g.validity(V1.doc_id) == (date(2022, 1, 1), V2_DATE, "removed")
    assert g.is_valid(V1.doc_id, date(2023, 6, 29)) and not g.is_valid(V1.doc_id, V2_DATE)
    assert g.document(V1.doc_id).status_version == "2.0"


def test_supersedes_by_version_sets_valid_from_and_replacement():
    g = VersionGraph.build([V1, V2], [raw(source_doc=V2.doc_id, type="supersedes", target_doc=V1.doc_id,
                                          effective_version="2.0", method="version_history")], CAL)
    assert g.validity(V2.doc_id) == (V2_DATE, None, "current")
    assert g.validity(V1.doc_id)[1:] == (V2_DATE, "superseded")
    assert g.replacements(V1.doc_id, date(2024, 1, 1)) == [V2.doc_id]
    assert g.replacements(V1.doc_id, date(2023, 1, 1)) == []  # v2 not valid yet


def test_renamed_to_is_a_replacement():
    g = VersionGraph.build([V1, GUIDE], [raw(type="renamed_to", target_doc=V1.doc_id, effective_version="2.0")], CAL)
    assert g.replacements(V1.doc_id, date(2024, 1, 1)) == ["migration"]
    assert g.validity(V1.doc_id)[2] == "current"  # a rename alone does not close the page


def test_non_content_docs_never_replacements():
    index = doc("index", kind="notice_list", content_bearing=False, issue_date=V2_DATE)
    g = VersionGraph.build([V1, index], [raw(source_doc="index", type="supersedes", target_doc=V1.doc_id,
                                             effective_date=V2_DATE)], CAL)
    assert g.validity(V1.doc_id)[2] == "superseded"
    assert g.replacements(V1.doc_id, date(2024, 1, 1)) == []


def test_unknown_version_on_an_edge_does_not_crash_or_close():
    g = VersionGraph.build([V1, GUIDE], [raw(type="removed_in", target_doc=V1.doc_id, effective_version="9.9",
                                             method="regex", confidence=0.7)], CAL)
    assert g.validity(V1.doc_id)[1] is None
    assert len(g.history(V1.doc_id)) == 1


def test_stub_takes_tenant_and_source_from_the_edge_source():
    g = VersionGraph.build([GUIDE], [raw(type="removed_in", target_ref="pydantic.v1.Config", effective_version="2.0")], CAL)
    [stub_id] = [d for d in g.doc_ids() if d != "migration"]
    stub = g.document(stub_id)
    assert (stub.tenant, stub.source, stub.provenance) == ("tenant_a", "Pydantic", "metadata_only")
    assert stub.status == "removed" and len(g.unresolved()) == 1


def test_resolves_by_ref_and_by_title():
    a = doc("a", refs=["REF-1"])
    b = doc("b", title="Fields")
    g = VersionGraph.build([a, b, GUIDE], [raw(type="deprecated_in", target_ref="REF-1", effective_version="2.0"),
                                           raw(type="deprecated_in", target_title="fields", effective_version="2.0")], CAL)
    assert g.validity("a")[2] == "deprecated" and g.validity("b")[2] == "deprecated"
    assert g.unresolved() == []


def test_save_load_keeps_calendar_dates(tmp_path):
    g = VersionGraph.build([V1, GUIDE], [raw(type="removed_in", target_doc=V1.doc_id, effective_version="2.0")], CAL)
    g.save(tmp_path / "graph.json")
    h = VersionGraph.load(tmp_path / "graph.json")
    assert h.validity(V1.doc_id) == g.validity(V1.doc_id)
    assert h.document(V1.doc_id).status_version == "2.0"


def test_a_version_never_closes_another_version_of_itself_by_title():
    # The Sept version of a direction lists an older circular it repeals; that row's title normalises to
    # the direction's own title, so title matching would point it at the current version.
    old = doc("md_pa@2025-09-15", title="Regulation of Payment Aggregator", issue_date=date(2025, 9, 15))
    new = doc("md_pa", title="Regulation of Payment Aggregator", issue_date=date(2025, 9, 15))  # same title key
    g = VersionGraph.build([old, new], [
        raw(source_doc=old.doc_id, type="repeals", target_title="Regulation of Payment Aggregator",
            effective_date=date(2025, 9, 15)),
        raw(source_doc=new.doc_id, type="supersedes", target_doc=old.doc_id, effective_date=date(2026, 11, 11)),
    ], CAL)
    assert g.validity(new.doc_id)[1:] == (None, "current")
    assert g.validity(old.doc_id)[1:] == (date(2026, 11, 11), "superseded")  # explicit version history still links
    assert len(g.unresolved()) == 1  # the repealed circular becomes a stub of its own
