from pdf_helpers import make_pdf

from opspilot.ingest.adapters.rbi_slice.parse import parse_file


def test_numbered_pdf_gets_paragraph_anchors(tmp_path):
    pdf = make_pdf(tmp_path / "c.pdf", [
        "Compliance with Know Your Customer norms",
        "1. The Reserve Bank has repealed the Master Direction with immediate effect.",
        "2. All references to the said Master Direction shall be read as references to the new Directions.",
    ])
    doc = parse_file(pdf, ocr=False)
    assert doc.ok
    assert {"1", "2"} <= {b.anchor for b in doc.blocks if b.anchor}
    assert doc.anchors == "paragraph"


def test_html_file_goes_to_html_parser(tmp_path):
    p = tmp_path / "x.html"
    p.write_text('<table class="tablebg"><tr><td><p>1. First paragraph of the circular.</p></td></tr></table>',
                 encoding="utf-8")
    doc = parse_file(p)
    assert doc.ok and doc.blocks[0].anchor == "1"


def test_unsupported_type(tmp_path):
    p = tmp_path / "x.docx"
    p.write_bytes(b"x")
    doc = parse_file(p)
    assert doc.ok is False and doc.failure_reason == "unsupported_type:.docx"
