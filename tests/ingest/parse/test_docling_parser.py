from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from opspilot.ingest.parse.docling_parser import parse_file


def make_pdf(path, lines):
    c = canvas.Canvas(str(path), pagesize=A4)
    y = 780
    for line in lines:
        c.drawString(72, y, line)
        y -= 40
    c.showPage()
    c.save()
    return path


def test_numbered_pdf_keeps_paragraph_ids(tmp_path):
    pdf = make_pdf(tmp_path / "c.pdf", [
        "Compliance with Know Your Customer norms",
        "1. The Reserve Bank has repealed the Master Direction with immediate effect.",
        "2. All references to the said Master Direction shall be read as references to the new Directions.",
    ])
    doc = parse_file(pdf, ocr=False)
    assert doc.ok
    assert {"1", "2"} <= {b.para_id for b in doc.blocks if b.para_id}


def test_empty_text_marks_failure(tmp_path):  # Review Focus 4
    doc = parse_file(make_pdf(tmp_path / "blank.pdf", []), ocr=False)
    assert doc.ok is False and doc.failure_reason == "no_text"
    assert doc.blocks == []


def test_html_file_goes_to_html_parser(tmp_path):
    p = tmp_path / "x.html"
    p.write_text('<table class="tablebg"><tr><td><p>1. First paragraph of the circular.</p></td></tr></table>',
                 encoding="utf-8")
    doc = parse_file(p)
    assert doc.ok and doc.blocks[0].para_id == "1"
