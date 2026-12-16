from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def make_pdf(path, lines):
    c = canvas.Canvas(str(path), pagesize=A4)
    y = 780
    for line in lines:
        c.drawString(72, y, line)
        y -= 40
    c.showPage()
    c.save()
    return path
