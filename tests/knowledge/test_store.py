from datetime import date

from helpers import make_meta

from opspilot.knowledge.version_graph.raw_edges import RawEdge
from opspilot.knowledge.version_graph.store import AmendmentGraph
from opspilot.knowledge.version_graph.versions import version_edges

D = date(2025, 11, 28)
KYC = make_meta(doc_id="rbi_dbr_2015-16_18", issue_date=date(2016, 2, 25), doc_type="master_direction",
                ref_numbers=["RBI/DBR/2015-16/18", "DBR.AML.BC.No.81/14.01.001/2015-16"],
                subject="Master Direction - Know Your Customer (KYC) Direction, 2016",
                source_url="https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=11566")
C100 = make_meta(doc_id="rbi_2025-26_100", issue_date=D, doc_type="withdrawal_list",
                 ref_numbers=["RBI/2025-26/100"], source_url="https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=13170&Mode=0")
PPI = make_meta(doc_id="rbi_dpss_2021-22_82", issue_date=date(2021, 8, 27), doc_type="master_direction",
                ref_numbers=["RBI/DPSS/2021-22/82"],
                subject="Master Directions on Prepaid Payment Instruments (PPIs) (Updated as on September 30, 2026)")


def edge(**kw):
    base = {"source_doc": "rbi_2025-26_100", "type": "withdraws", "effective_date": D,
                "evidence_text": "row", "method": "official_list", "confidence": 1.0}
    base.update(kw)
    return RawEdge(**base)


def test_resolves_target_by_any_ref():
    g = AmendmentGraph.build([KYC, C100], [edge(target_ref="DBR.AML.BC.No.81/14.01.001/2015-16")])
    assert [e.target_doc for e in g.history("rbi_dbr_2015-16_18")] == ["rbi_dbr_2015-16_18"]
    assert g.unresolved() == []


def test_resolves_target_by_page_id():
    g = AmendmentGraph.build([KYC, C100], [edge(target_page_id=11566)])
    assert g.history("rbi_dbr_2015-16_18")[0].source_doc == "rbi_2025-26_100"


def test_resolves_target_by_title_ignoring_updated_as_on():
    g = AmendmentGraph.build([PPI], [edge(source_doc="rbi_2025-26_101", type="amends", target_para="6.1",
                                          target_title="Master Directions on Prepaid Payment Instruments (PPIs)")])
    assert g.validity("rbi_dpss_2021-22_82")[2] == "amended"


def test_annex_target_not_in_corpus_creates_stub():  # Review Focus 3
    g = AmendmentGraph.build([C100], [edge(target_ref="ACD.No.1096/BS.C.55-44", target_title="Advances")])
    [stub] = [d for d in g.doc_ids() if d != "rbi_2025-26_100"]
    assert g.meta(stub).provenance == "metadata_only"
    assert g.validity(stub)[1] == D and g.validity(stub)[2] == "withdrawn"
    assert len(g.unresolved()) == 1


def test_missing_source_document_becomes_stub_too():
    g = AmendmentGraph.build([KYC], [edge(target_ref="DBR.AML.BC.No.81/14.01.001/2015-16")])
    assert g.meta("rbi_2025-26_100").provenance == "metadata_only"


def test_self_edges_are_ignored():
    g = AmendmentGraph.build([KYC], [edge(source_doc=KYC.doc_id, target_ref="RBI/DBR/2015-16/18")])
    assert g.history(KYC.doc_id) == []


def test_version_chain():
    old = make_meta(doc_id="x@2025-09-15", sha256="1", issue_date=date(2025, 9, 15),
                    subject="Master Direction on PA (Updated as on Sep 15, 2025)")
    new = make_meta(doc_id="x", sha256="2", issue_date=date(2025, 9, 15),
                    subject="Master Direction on PA (Updated as on November 11, 2026)")
    g = AmendmentGraph.build([old, new], version_edges([old, new]))
    assert g.validity("x@2025-09-15") == (date(2025, 9, 15), date(2026, 11, 11), "superseded")
    assert g.validity("x") == (date(2026, 11, 11), None, "current")
    assert g.replacements("x@2025-09-15", date(2026, 12, 1)) == ["x"]
    assert g.is_valid("x@2025-09-15", date(2026, 1, 1)) and not g.is_valid("x", date(2026, 1, 1))


def test_replacements_follow_chain():
    a = make_meta(doc_id="a", issue_date=date(2010, 1, 1))
    b = make_meta(doc_id="b", issue_date=date(2015, 1, 1), ref_numbers=["RBI/2014-15/2"])
    c = make_meta(doc_id="c", issue_date=date(2020, 1, 1), ref_numbers=["RBI/2019-20/3"])
    raw = [edge(source_doc="b", type="repeals", target_title="a-title", effective_date=date(2015, 1, 1)),
           edge(source_doc="c", type="repeals", target_ref="RBI/2014-15/2", effective_date=date(2020, 1, 1))]
    a = a.model_copy(update={"subject": "a-title"})
    g = AmendmentGraph.build([a, b, c], raw)
    assert g.replacements("a", date(2016, 1, 1)) == ["b"]
    assert g.replacements("a", date(2021, 1, 1)) == ["c"]


def test_withdrawals_are_not_replacements():
    g = AmendmentGraph.build([KYC, C100], [edge(target_ref="DBR.AML.BC.No.81/14.01.001/2015-16")])
    assert g.replacements(KYC.doc_id, date(2026, 1, 1)) == []


def test_save_load_round_trip(tmp_path):
    g = AmendmentGraph.build([KYC, C100], [edge(target_ref="DBR.AML.BC.No.81/14.01.001/2015-16"),
                                           edge(target_ref="ACD.No.1096/BS.C.55-44")])
    g.save(tmp_path / "graph.json")
    h = AmendmentGraph.load(tmp_path / "graph.json")
    assert sorted(h.doc_ids()) == sorted(g.doc_ids())
    assert h.validity(KYC.doc_id) == g.validity(KYC.doc_id)
    assert len(h.unresolved()) == len(g.unresolved())
