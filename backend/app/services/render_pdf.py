from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, PageBreak, Table, TableStyle, KeepTogether
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics
from ..models import Document, Chunk


def build_study_pdf(document: Document, chunks: list[Chunk], output: Path) -> str:
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Cover", parent=styles["Title"], alignment=TA_CENTER, fontSize=28, leading=34, textColor=colors.HexColor("#17324D"), spaceAfter=18))
    styles.add(ParagraphStyle(name="Chapter", parent=styles["Heading1"], fontSize=18, textColor=colors.HexColor("#17324D"), spaceBefore=18, spaceAfter=8))
    styles.add(ParagraphStyle(name="Section", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#167D8D"), spaceBefore=10, spaceAfter=5))
    styles.add(ParagraphStyle(name="BodyStudy", parent=styles["BodyText"], fontSize=9.5, leading=14, spaceAfter=7))
    styles.add(ParagraphStyle(name="Callout", parent=styles["BodyText"], backColor=colors.HexColor("#EAF5F4"), borderColor=colors.HexColor("#6FB8B5"), borderWidth=0.7, borderPadding=8, fontSize=9.5, leading=13, spaceBefore=5, spaceAfter=10))

    def footer(canvas, doc):
        canvas.saveState(); canvas.setFont("Helvetica", 8); canvas.setFillColor(colors.grey)
        canvas.drawCentredString(A4[0] / 2, 12 * mm, f"Local Study Material • {doc.page}")
        canvas.restoreState()

    frame = Frame(18 * mm, 20 * mm, A4[0] - 36 * mm, A4[1] - 38 * mm, id="normal")
    pdf = BaseDocTemplate(str(output), pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm, topMargin=18 * mm, bottomMargin=20 * mm)
    pdf.addPageTemplates([PageTemplate(id="study", frames=frame, onPage=footer)])
    story = [Spacer(1, 55 * mm), Paragraph(_safe(document.title), styles["Cover"]), Paragraph("AI-generated study material", styles["BodyText"]), Spacer(1, 10 * mm), Paragraph("Source-grounded • Private • Local", styles["BodyText"]), PageBreak(), Paragraph("Contents", styles["Chapter"])]
    sections = []
    for chunk in chunks:
        if chunk.section not in sections:
            sections.append(chunk.section)
    story.extend([Paragraph(f"{i}. {_safe(s)}", styles["BodyStudy"]) for i, s in enumerate(sections, 1)])
    story.append(PageBreak())
    for i, chunk in enumerate(chunks, 1):
        story.append(KeepTogether([Paragraph(f"{i}. {_safe(chunk.section)}", styles["Chapter"]), Paragraph(f"Source pages: {chunk.page_start}–{chunk.page_end}", styles["Section"])]))
        content = (chunk.summary or chunk.source_text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        for paragraph in content.split("\n"):
            if paragraph.strip():
                style = styles["Callout"] if any(x in paragraph.lower() for x in ("important", "remember", "exam tip")) else styles["BodyStudy"]
                story.append(Paragraph(paragraph.replace("**", ""), style))
    pdf.build(story)
    return str(output)


def _safe(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
