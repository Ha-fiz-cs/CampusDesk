from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph


def make_certificate(*, config, student, department, certificate_type, issued_on, ref):
    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4)
    width, height = A4
    ink = HexColor("#14233d")
    muted = HexColor("#516078")
    accent = HexColor("#3454b4")
    line = HexColor("#d9e2f4")
    margin = 58
    pdf.setTitle(f"{certificate_type} | {ref}")
    pdf.setAuthor(config["APP_NAME"])
    pdf.setFillColor(white)
    pdf.rect(0, 0, width, height, stroke=0, fill=1)
    pdf.setStrokeColor(line)
    pdf.roundRect(33, 34, width - 66, height - 68, 12, stroke=1, fill=0)

    def paragraph(text, top, *, size, color=ink, bold=False):
        style = ParagraphStyle(
            "certificate", fontName="Helvetica-Bold" if bold else "Helvetica",
            fontSize=size, leading=size * 1.28, textColor=color,
        )
        block = Paragraph(escape(text), style)
        _, block_height = block.wrap(width - 2 * margin, top)
        block.drawOn(pdf, margin, top - block_height)
        return top - block_height

    top = paragraph(config["APP_NAME"], height - 72, size=13, color=accent, bold=True)
    top = paragraph(config["COLLEGE_NAME"], top - 8, size=13, bold=True)
    pdf.setStrokeColor(line)
    pdf.line(margin, top - 19, width - margin, top - 19)
    top = paragraph("DEMO — NOT FOR OFFICIAL USE", top - 55, size=12, color=accent, bold=True)
    top = paragraph(certificate_type, top - 22, size=34, bold=True)
    top = paragraph("Sample document for the IEDC Campus Forge prototype.", top - 10, size=12, color=muted)
    for label, value in (
        ("Student name", student), ("Department", department),
        ("Issue date", issued_on), ("Request reference", ref),
    ):
        top = paragraph(label, top - 32, size=11, color=muted, bold=True)
        top = paragraph(value, top - 6, size=17, bold=True)
    pdf.setStrokeColor(line)
    pdf.line(margin, 108, width - margin, 108)
    paragraph("DEMO — NOT FOR OFFICIAL USE", 88, size=11, color=accent, bold=True)
    pdf.showPage()
    pdf.save()
    return output.getvalue()
