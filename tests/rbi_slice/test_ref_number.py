import pytest

from opspilot.ingest.adapters.rbi_slice.ref_number import extract_ref_numbers, parse_npci_oc


@pytest.mark.parametrize("text,kind,norm", [
    ("RBI/2025-26/101", "rbi_serial", "RBI/2025-26/101"),
    ("CO.DPSS.POLC.No.S-955/02-30-010/2025-26", "dept_ref", "CO.DPSS.POLC.No.S-955/02-30-010/2025-26"),
    ("DBR.AML.BC.No.81/14.01.001/2015-16", "dept_ref", "DBR.AML.BC.No.81/14.01.001/2015-16"),
    ("NPCI/UPI/OC-95/2020-21", "npci_oc", "NPCI/UPI/OC-95/2020-21"),
    ("OC 107 A – Addendum to Circular for revision of RRN", "npci_oc", "OC-107A"),
    ("OC 197 – Implementation of 10 settlement cycles", "npci_oc", "OC-197"),
    ("OC 141B", "npci_oc", "OC-141B"),
])
def test_extract_single(text, kind, norm):
    [r] = extract_ref_numbers(text)
    assert (r.kind, r.normalized) == (kind, norm)


def test_extract_multiple_in_order_and_dedup():
    t = ("RBI/2025-26/101 ... refers to DBR.AML.BC.No.81/14.01.001/2015-16 "
         "and again RBI/2025-26/101")
    assert [r.normalized for r in extract_ref_numbers(t)] == [
        "RBI/2025-26/101", "DBR.AML.BC.No.81/14.01.001/2015-16"]


def test_npci_full_ref_not_double_counted():
    assert [r.normalized for r in extract_ref_numbers("NPCI/UPI/OC-95/2020-21")] == [
        "NPCI/UPI/OC-95/2020-21"]


def test_no_false_positive_on_dates_and_paragraphs():
    assert extract_ref_numbers("dated 28/11/2025, paragraph 6.1(a) of 2016") == []


def test_no_false_positive_on_words_containing_oc():
    assert extract_ref_numbers("PROCESS 2024 and DOC 12") == []


def test_parse_npci_oc():
    assert parse_npci_oc("OC 107 A") == ("107", "a")
    assert parse_npci_oc("NPCI/UPI/OC-95/2020-21") == ("95", "")
    assert parse_npci_oc("OC-141B") == ("141", "b")


def test_department_prefixed_rbi_serial():  # format seen on the live PA Master Direction (2025)
    [r] = extract_ref_numbers("RBI/DPSS/2025-26/141")
    assert (r.kind, r.normalized) == ("rbi_serial", "RBI/DPSS/2025-26/141")
