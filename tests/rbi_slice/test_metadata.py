from datetime import UTC, date, datetime

import pytest
from helpers import FIXTURES, make_meta

from opspilot.ingest.adapters.rbi_slice.metadata import (
    classify,
    dedupe,
    extract_metadata,
    metadata_only,
    parse_date,
)
from opspilot.ingest.adapters.rbi_slice.ref_number import extract_ref_numbers
from opspilot.ingest.listing import Listing
from opspilot.ingest.manifest import FetchRecord
from opspilot.ingest.parse.html_parser import parse_rbi_html

FIX = FIXTURES / "rbi"


def parsed(name):
    return parse_rbi_html((FIX / name).read_text(encoding="utf-8"), source_sha256="abc")


def rec(title, url="https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=13171&Mode=0",
        version_label=None, sha="abc"):
    return FetchRecord(url=url, final_url=url, fetched_at=datetime(2026, 12, 15, tzinfo=UTC),
                       sha256=sha, content_type="text/html", local_path="x", issuer="RBI",
                       source_page="p", provenance="official", http_status=200, title=title,
                       version_label=version_label)


def test_extract_circular_101():
    meta = extract_metadata(parsed("circ_13171.html"),
                            rec("Compliance with Know Your Customer (KYC) norms"), ["kyc"])
    assert meta.doc_id == "rbi_2025-26_101"
    assert meta.ref_numbers[:2] == ["RBI/2025-26/101", "CO.DPSS.POLC.No.S-955/02-30-010/2025-26"]
    assert meta.issue_date == date(2025, 11, 28)
    assert meta.department == "DPSS"
    assert meta.addressees == ["All Payment System Providers and Payment System Participants"]
    assert meta.subject == "Compliance with Know Your Customer (KYC) norms"
    assert meta.doc_type == "circular" and meta.language == "en" and meta.topics == ["kyc"]


def test_extract_master_direction_pa():
    meta = extract_metadata(parsed("md_12896.html"), rec(
        "Master Direction on Regulation of Payment Aggregator (PA) (Updated as on November 11, 2026)",
        url="https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12896"), ["payment_aggregator"])
    assert meta.doc_id == "rbi_dpss_2025-26_141"
    assert meta.doc_type == "master_direction"
    assert meta.issue_date == date(2025, 9, 15)
    assert len(meta.addressees) == 3


@pytest.mark.parametrize("title,expected", [
    ("Master Directions on Prepaid Payment Instruments (PPIs)", "master_direction"),
    ("OC 107 A – Addendum to Circular for revision of RRN", "npci_addendum"),
    ("OC 197 – Implementation of 10 settlement cycles", "npci_oc"),
    ("Frequently Asked Questions on PPIs", "faq"),
    ("Consolidation of Regulations – Withdrawal of circulars", "withdrawal_list"),
    ("Amendment to Master Direction on PPIs", "amendment"),
    ("Compliance with Know Your Customer (KYC) norms", "circular"),
])
def test_classify(title, expected):
    issuer = "NPCI" if title.startswith("OC") else "RBI"
    assert classify(title, extract_ref_numbers(title), issuer) == expected


def test_dedupe_same_hash_old_and_new_site():  # DATA.md §5
    a = make_meta(doc_id="rbi_2025-26_101", sha256="x", source_url="https://rbi.org.in/a")
    b = make_meta(doc_id="rbi_2025-26_101", sha256="x", source_url="https://website.rbi.org.in/a")
    assert len(dedupe([a, b])) == 1


def test_dedupe_versions_keep_newest_plain_id():
    old = make_meta(doc_id="rbi_dpss_2025-26_141", sha256="v1",
                    subject="Master Direction on PA (Updated as on Sep 15, 2025)")
    new = make_meta(doc_id="rbi_dpss_2025-26_141", sha256="v2",
                    subject="Master Direction on PA (Updated as on November 11, 2026)")
    ids = sorted(m.doc_id for m in dedupe([new, old]))
    assert ids == ["rbi_dpss_2025-26_141", "rbi_dpss_2025-26_141@2025-09-15"]


def test_metadata_only_npci():
    m = metadata_only(Listing(url=None, title="OC 150 – Some operational change", issuer="NPCI",
                              listed_date=date(2023, 1, 5), source_page="p", ref_hint="OC-150",
                              public=False))
    assert m.provenance == "metadata_only" and m.doc_id == "npci_upi_oc_150"
    assert m.issue_date == date(2023, 1, 5) and m.sha256 is None


def test_archived_version_date_comes_from_version_label():  # review I-1
    meta = extract_metadata(parsed("hist_12896_361.html"), rec(
        "Master Direction on Regulation of Payment Aggregator (PA)",
        url="https://www.rbi.org.in/Scripts/NotificationPreVersion.aspx?id=12896&Histid=361",
        version_label="Updated as on Sep 15, 2025"), [])
    assert meta.doc_id == "rbi_dpss_2025-26_141"
    assert meta.version_date == date(2025, 9, 15)


def test_live_page_version_date_from_subject():
    meta = extract_metadata(parsed("md_12896.html"), rec(
        "Master Direction on Regulation of Payment Aggregator (PA) (Updated as on November 11, 2026)",
        url="https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12896"), [])
    assert meta.version_date == date(2026, 11, 11)


def test_archive_fetched_today_does_not_become_newest():  # review I-1 failure scenario
    live = extract_metadata(parsed("md_12896.html"), rec(
        "Master Direction on Regulation of Payment Aggregator (PA) (Updated as on November 11, 2026)",
        url="https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12896", sha="live"), [])
    old = extract_metadata(parsed("hist_12896_361.html"), rec(
        "Master Direction on Regulation of Payment Aggregator (PA)",
        url="https://www.rbi.org.in/Scripts/NotificationPreVersion.aspx?id=12896&Histid=361",
        version_label="Updated as on Sep 15, 2025", sha="old"), [])
    by_id = {m.doc_id: m for m in dedupe([old, live])}
    assert by_id["rbi_dpss_2025-26_141"].sha256 == "live"
    assert by_id["rbi_dpss_2025-26_141@2025-09-15"].sha256 == "old"


def test_parse_date_dash_style():  # "Updated as on 06-11-2024" in RBI's withdrawn list
    assert parse_date("Updated as on 06-11-2024") == date(2024, 11, 6)


def test_dedupe_ids_unique_when_versions_share_a_date():  # review I-2
    newest = make_meta(doc_id="x", sha256="n", version_date=date(2026, 11, 11))
    a = make_meta(doc_id="x", sha256="a", version_date=date(2025, 9, 15),
                  fetched_at=datetime(2026, 1, 1, tzinfo=UTC))
    b = make_meta(doc_id="x", sha256="b", version_date=date(2025, 9, 15),
                  fetched_at=datetime(2026, 6, 1, tzinfo=UTC))  # e.g. RBI's archive copy, fetched later
    out = dedupe([newest, a, b])
    ids = [m.doc_id for m in out]
    assert len(ids) == len(set(ids)) == 2
    assert next(m for m in out if m.doc_id == "x@2025-09-15").sha256 == "b"
