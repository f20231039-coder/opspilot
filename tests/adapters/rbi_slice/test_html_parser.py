
from helpers import FIXTURES

from opspilot.ingest.adapters.rbi_slice.html_parser import parse_rbi_html

FIX = FIXTURES / "rbi"


def parse(name):
    return parse_rbi_html((FIX / name).read_text(encoding="utf-8"), source_sha256="x")


def test_circular_101_paragraphs_and_annex_table():
    doc = parse("circ_13171.html")
    assert doc.ok
    ids = [b.anchor for b in doc.blocks if b.anchor]
    assert "2" in ids and "3" in ids
    annex = [b for b in doc.blocks if b.kind == "table"]
    assert annex and "6.1" in annex[0].text and annex[0].text.count("|") > 4


def test_md_heading_and_repeal_paragraph():
    doc = parse("md_12896.html")
    assert any(b.kind == "heading" and "Repeal and Savings" in b.text for b in doc.blocks)
    repeal = next(b for b in doc.blocks if b.text.startswith("19. The following circulars"))
    assert repeal.anchor == "19"
    first_item = doc.blocks[doc.blocks.index(repeal) + 1]
    assert first_item.anchor == "19(a)"


def test_header_blocks_come_first():
    doc = parse("circ_13170.html")
    head = " ".join(b.text for b in doc.blocks[:4])
    assert "RBI/2025-26/100" in head and "November 28, 2025" in head


def test_no_navigation_noise():
    doc = parse("circ_13170.html")
    assert not any("All Months" in b.text or "Previous Versions" in b.text for b in doc.blocks)


def test_headings_give_section_paths():
    doc = parse("md_12896.html")
    repeal = next(b for b in doc.blocks if b.text.startswith("19. The following circulars"))
    assert repeal.section_path and "Repeal and Savings" in repeal.section_path[-1]
    assert doc.title  # first heading
