from io import BytesIO

import fitz
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

from yelen_notes.services.numbered_pdf_canvas import NumberedCanvas


def test_numbered_canvas_adds_current_and_total_pages_to_direct_pdfs():
    output = BytesIO()
    pdf = NumberedCanvas(output, pagesize=A4)
    pdf.drawString(50, 700, "First page")
    pdf.showPage()
    pdf.drawString(50, 700, "Second page")
    pdf.save()

    document = fitz.open(stream=output.getvalue(), filetype="pdf")
    assert len(document) == 2
    assert "1/2" in document[0].get_text()
    assert "2/2" in document[1].get_text()


def test_numbered_canvas_does_not_add_a_blank_page_after_final_show_page():
    output = BytesIO()
    pdf = NumberedCanvas(output, pagesize=A4)
    pdf.drawString(50, 700, "Only page")
    pdf.showPage()
    pdf.save()

    document = fitz.open(stream=output.getvalue(), filetype="pdf")
    assert len(document) == 1
    assert "1/1" in document[0].get_text()


def test_numbered_canvas_works_as_reportlab_platypus_canvasmaker():
    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4)
    normal_style = getSampleStyleSheet()["Normal"]
    document.build(
        [Paragraph("First page", normal_style), PageBreak(), Paragraph("Second page", normal_style)],
        canvasmaker=NumberedCanvas,
    )

    pdf = fitz.open(stream=output.getvalue(), filetype="pdf")
    assert len(pdf) == 2
    assert "1/2" in pdf[0].get_text()
    assert "2/2" in pdf[1].get_text()
