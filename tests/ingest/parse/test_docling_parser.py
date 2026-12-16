from pdf_helpers import make_pdf

from opspilot.ingest.parse.docling_parser import parse_pdf


def test_pdf_text_becomes_blocks_without_source_specific_anchors(tmp_path):
    pdf = make_pdf(tmp_path / "c.pdf", [
        "Compliance with Know Your Customer norms",
        "1. The Reserve Bank has repealed the Master Direction with immediate effect.",
    ])
    doc = parse_pdf(pdf, ocr=False)
    assert doc.ok and len(doc.source_sha256) == 64
    assert any("repealed the Master Direction" in b.text for b in doc.blocks)
    assert all(b.anchor is None for b in doc.blocks)  # numbering is the adapter's job


def test_empty_text_marks_failure(tmp_path):  # Review Focus 4
    doc = parse_pdf(make_pdf(tmp_path / "blank.pdf", []), ocr=False)
    assert doc.ok is False and doc.failure_reason == "no_text"
    assert doc.blocks == []
