from datetime import date

from helpers import FIXTURES, make_doc

from opspilot.ingest.adapters.rbi_slice.html_parser import parse_rbi_html
from opspilot.ingest.adapters.rbi_slice.official_lists import (
    modification_annex_edges,
    page_id,
    repeal_section_edges,
    withdrawn_dor_edges,
)

FIX = FIXTURES / "rbi"
FETCHED = date(2026, 12, 15)


def html(name):
    return (FIX / name).read_text(encoding="utf-8")


PA = make_doc(doc_id="rbi_dpss_2025-26_141", kind="regulation",
               issue_date=date(2025, 9, 15), refs=["RBI/DPSS/2025-26/141"])


def test_page_id():
    assert page_id("https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=13297&amp;Mode=0") == 13297
    assert page_id("https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=13297&Mode=0") == 13297
    assert page_id("https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12896") == 12896
    assert page_id("https://www.rbi.org.in/Scripts/NotificationPreVersion.aspx?id=12896&Histid=361") is None
    assert page_id("https://rbi.org.in/scripts/FS_Notification.aspx?Id=6166&fn=9&Mode=0") == 6166
    assert page_id("#ANN3") is None


def test_pa_repeal_section_edges():
    edges = repeal_section_edges(html("md_12896.html"), PA)
    targets = {e.target_key for e in edges}
    # para 19 items a-c, para 20 inline links, Annexure-3 table
    assert {f"page:{n}" for n in (6107, 8030, 10037, 5379, 6166, 6176, 11822, 12050, 12561)} <= targets
    assert len(edges) == len(targets)  # no duplicates
    assert all(e.type == "repeals" and e.method == "official_list" and e.confidence == 1.0
               and e.source_doc == "rbi_dpss_2025-26_141" and e.tenant == PA.tenant and e.effective_date == date(2025, 9, 15)
               for e in edges)
    annex = next(e for e in edges if e.target_key == "page:11822")
    assert annex.target_ref == "DPSS.CO.PD.No.1810/02.14.008/2019-20"


def test_circular_without_repeal_section_has_no_edges():
    assert repeal_section_edges(html("circ_13170.html"), make_doc(doc_id="rbi_2025-26_100")) == []


def test_withdrawn_dor_consolidation_rows():
    edges = withdrawn_dor_edges(html("withdrawn_dor.html"), tenant="tenant_b", fetched=FETCHED)
    kyc = [e for e in edges if e.target_ref == "DBR.AML.BC.No.81/14.01.001/2015-16"]
    assert kyc and all(e.source_doc == "rbi_2025-26_100" and e.type == "withdraws"
                       and e.effective_date == date(2025, 11, 28) for e in kyc)
    old = next(e for e in edges if e.target_ref == "ACD.No.1096/BS.C.55-44")
    assert old.target_key is None and old.effective_date == date(2025, 11, 28)


def test_withdrawn_dor_rows_on_or_after_consolidation_have_observed_date_only():
    edges = withdrawn_dor_edges(html("withdrawn_dor.html"), tenant="tenant_b", fetched=FETCHED)
    later = [e for e in edges if e.target_ref and e.target_ref.startswith(("DOR.CRE.REC.402", "RBI/DOR/2025-26/269"))]
    assert len(later) == 2
    assert all(e.effective_date is None and e.observed_date == FETCHED for e in later)


def test_modification_annex_101():
    src = make_doc(doc_id="rbi_2025-26_101", issue_date=date(2025, 11, 28))
    parsed = parse_rbi_html(html("circ_13171.html"), source_sha256="x")
    edges = modification_annex_edges(parsed, src)
    ppi = [e for e in edges if e.target_title and "Prepaid Payment Instruments" in e.target_title]
    assert ppi and ppi[0].type == "amends" and ppi[0].target_para == "6.1"
    assert ppi[0].effective_date == date(2025, 11, 28) and ppi[0].method == "official_list"


def test_circular_that_only_communicated_a_repeal_is_not_repealed():
    page = ('<html><body><p>80. With the issue of these Directions, the existing Directions, instructions, and '
            'guidelines relating to Know Your Customer stand repealed, as communicated vide circular '
            '<a href="https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=13170&amp;Mode=0">'
            'DOR.RRC.REC.302/33-01-010/2025-26</a> dated November 28, 2025. The circular '
            '<a href="https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=10292&amp;Mode=0">'
            'DBR.AML.BC.No.81/14.01.001/2015-16</a> is also repealed.</p></body></html>')
    kyc = make_doc(doc_id="rbi_dor_2025-26_169", kind="regulation", issue_date=date(2025, 11, 28))
    assert [e.target_key for e in repeal_section_edges(page, kyc)] == ["page:10292"]
