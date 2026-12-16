from datetime import date

from helpers import FIXTURES, make_doc

from opspilot.ingest.adapters.rbi_slice.html_parser import parse_rbi_html
from opspilot.ingest.adapters.rbi_slice.numbering import number_blocks
from opspilot.ingest.adapters.rbi_slice.text_edges import text_edges
from opspilot.ingest.parse.blocks import ParsedDoc, build_blocks

FIX = FIXTURES / "rbi"
C101 = make_doc(doc_id="rbi_2025-26_101", issue_date=date(2025, 11, 28),
                 refs=["RBI/2025-26/101", "CO.DPSS.POLC.No.S-955/02-30-010/2025-26"])


def doc(*paras):
    return ParsedDoc(source_sha256="x", title="", ok=True, failure_reason=None, used_ocr=False,
                     blocks=number_blocks(build_blocks([("text", p, None) for p in paras])), anchors="paragraph")


def test_repeal_sentence_in_circular_101():
    parsed = parse_rbi_html((FIX / "circ_13171.html").read_text(encoding="utf-8"), source_sha256="x")
    edges = text_edges(parsed, C101)
    kyc = [e for e in edges if e.target_ref == "DBR.AML.BC.No.81/14.01.001/2015-16"]
    assert len(kyc) == 1
    assert kyc[0].type == "repeals" and kyc[0].method == "regex" and kyc[0].confidence == 0.7
    assert kyc[0].effective_date == date(2025, 11, 28)


def test_mention_without_action_is_a_reference():
    edges = text_edges(doc("2. Please refer to circular RBI/2019-20/174 on the subject."), C101)
    assert [(e.type, e.target_ref) for e in edges] == [("references", "RBI/2019-20/174")]


def test_action_beats_reference_for_same_target():
    edges = text_edges(doc("2. Please refer to RBI/2019-20/174.",
                           "3. Circular RBI/2019-20/174 is hereby withdrawn."), C101)
    assert [(e.type, e.target_ref) for e in edges] == [("withdraws", "RBI/2019-20/174")]


def test_amendment_verbs():
    edges = text_edges(doc("4. Paragraph 6.1 of circular RBI/2021-22/82 shall be substituted as under."), C101)
    assert edges[0].type == "amends"


def test_self_references_are_ignored():
    assert text_edges(doc("1. This circular RBI/2025-26/101 is issued today."), C101) == []
