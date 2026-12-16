from datetime import date

from helpers import make_doc

from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.graph import VersionGraph
from opspilot.knowledge.version_graph.raw_edges import RawEdge

D = date(2025, 11, 28)
OLD = make_doc(doc_id="old", issue_date=date(2016, 2, 25), refs=["RBI/2015-16/1"])
NEW = make_doc(doc_id="new", issue_date=D, refs=["RBI/2025-26/101"])
CAL = VersionCalendar("tenant_b", {})


def build(**kw):
    e = {"tenant": "tenant_b", "source_doc": "new", "type": "repeals", "target_ref": "RBI/2015-16/1", "effective_date": D,
             "evidence_text": "x", "method": "official_list", "confidence": 1.0}
    e.update(kw)
    return VersionGraph.build([OLD, NEW], [RawEdge(**e)], CAL)


def test_validity():  # repealed on D: valid the day before, invalid from D on
    g = build()
    assert g.is_valid("old", date(2025, 11, 27))
    assert not g.is_valid("old", D) and not g.is_valid("old", date(2026, 1, 1))
    assert g.validity("old") == (date(2016, 2, 25), D, "superseded")
    assert g.validity("new") == (D, None, "current")


def test_not_valid_before_issue():
    assert not build().is_valid("new", date(2025, 1, 1))


def test_withdrawn_status():
    assert build(type="withdraws").validity("old")[2] == "withdrawn"


def test_withdrawn_unknown_date_valid_until_observed():
    g = build(type="withdraws", effective_date=None, observed_date=date(2026, 12, 15))
    assert g.is_valid("old", date(2026, 12, 14)) and not g.is_valid("old", date(2026, 12, 15))


def test_earliest_closing_edge_wins():
    g = VersionGraph.build([OLD, NEW, make_doc(doc_id="later", issue_date=date(2026, 3, 1))], [
        RawEdge(tenant="tenant_b", source_doc="later", type="withdraws", target_ref="RBI/2015-16/1", effective_date=date(2026, 3, 1),
                evidence_text="x", method="official_list", confidence=1.0),
        RawEdge(tenant="tenant_b", source_doc="new", type="repeals", target_ref="RBI/2015-16/1", effective_date=D,
                evidence_text="x", method="official_list", confidence=1.0)], CAL)
    assert g.validity("old")[1] == D and g.validity("old")[2] == "superseded"


def test_amended_status():
    g = build(type="amends", target_para="6.1")
    assert g.validity("old") == (date(2016, 2, 25), None, "amended")


def test_boundary_as_of_equals_valid_to_is_invalid():  # Review Focus 2
    g = build()
    valid_to = g.validity("old")[1]
    assert not g.is_valid("old", valid_to) and g.is_valid("old", date.fromordinal(valid_to.toordinal() - 1))
