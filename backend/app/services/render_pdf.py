import math
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, PageBreak, KeepTogether

from ..models import Document, Chunk


def build_study_pdf(document: Document, chunks: list[Chunk], output: Path) -> str:
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Cover", parent=styles["Title"], alignment=TA_CENTER, fontSize=24, leading=29, textColor=colors.HexColor("#17324D"), spaceAfter=14))
    styles.add(ParagraphStyle(name="Chapter", parent=styles["Heading1"], fontSize=10, leading=12, textColor=colors.HexColor("#17324D"), spaceBefore=4, spaceAfter=2))
    styles.add(ParagraphStyle(name="Section", parent=styles["Heading2"], fontSize=7.5, leading=9, textColor=colors.HexColor("#167D8D"), spaceBefore=1, spaceAfter=1))
    styles.add(ParagraphStyle(name="BodyStudy", parent=styles["BodyText"], fontSize=7.2, leading=8.5, spaceAfter=2))
    styles.add(ParagraphStyle(name="Callout", parent=styles["BodyText"], backColor=colors.HexColor("#EAF5F4"), borderColor=colors.HexColor("#6FB8B5"), borderWidth=0.4, borderPadding=3, fontSize=7.2, leading=8.5, spaceBefore=1, spaceAfter=3))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.grey)
        canvas.drawCentredString(A4[0] / 2, 10 * mm, f"Local Study Material • {doc.page}")
        canvas.restoreState()

    gutter = 6 * mm
    column_width = (A4[0] - 36 * mm - gutter) / 2
    frame_height = A4[1] - 38 * mm
    frames = [
        Frame(18 * mm, 20 * mm, column_width, frame_height, id="left"),
        Frame(18 * mm + column_width + gutter, 20 * mm, column_width, frame_height, id="right"),
    ]
    pdf = BaseDocTemplate(str(output), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=20 * mm)
    pdf.addPageTemplates([PageTemplate(id="compact", frames=frames, onPage=footer)])

    # Keep each chunk compact so the notes are approximately one-tenth the
    # source length instead of reproducing the whole book.
    max_chars = 420
    story = [
        Spacer(1, 45 * mm),
        Paragraph(_safe(document.title), styles["Cover"]),
        Paragraph("Compact AI-generated study notes", styles["BodyText"]),
        Spacer(1, 8 * mm),
        Paragraph("Source-grounded • Private • Local", styles["BodyText"]),
        PageBreak(),
        Paragraph("Contents", styles["Chapter"]),
    ]
    sections = []
    for chunk in chunks:
        if chunk.section not in sections:
            sections.append(chunk.section)
    story.extend([Paragraph(f"{i}. {_safe(s)}", styles["BodyStudy"]) for i, s in enumerate(sections, 1)])
    story.append(PageBreak())

    for i, chunk in enumerate(chunks, 1):
        content = (chunk.summary or chunk.source_text).strip()
        if len(content) > max_chars:
            content = content[:max_chars].rsplit(" ", 1)[0] + " …"
        content = _safe(content).replace("**", "")
        style = styles["Callout"] if any(x in content.lower() for x in ("important", "remember", "exam tip")) else styles["BodyStudy"]
        story.append(KeepTogether([
            Paragraph(f"{i}. {_safe(chunk.section)}", styles["Chapter"]),
            Paragraph(f"Pages {chunk.page_start}–{chunk.page_end}", styles["Section"]),
            Paragraph(content, style),
        ]))

    pdf.build(story)
    return str(output)


def _safe(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
