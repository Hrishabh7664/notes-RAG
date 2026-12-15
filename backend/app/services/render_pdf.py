"""ReportLab PDF generation service creating a 2-column A4 study booklet."""
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any
from reportlab.lib import colors  # type: ignore[import-untyped]
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT  # type: ignore[import-untyped]
from reportlab.lib.pagesizes import A4  # type: ignore[import-untyped]
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle  # type: ignore[import-untyped]
from reportlab.lib.units import mm  # type: ignore[import-untyped]
from reportlab.platypus import (  # type: ignore[import-untyped]
    BaseDocTemplate,
    PageTemplate,
    Frame,
    Paragraph,
    Spacer,
    PageBreak,
    KeepTogether,
    Table,
    TableStyle,
    Image,
)
from ..config import settings
from ..models import Document, Chunk

logger = logging.getLogger(__name__)


def _safe(text: str) -> str:
    """Escape XML special characters for ReportLab Paragraphs."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _format_list_field(field_value: str | None) -> str:
    """Format string or JSON list field into a clean bulleted text representation."""
    if not field_value:
        return ""
    try:
        parsed = json.loads(field_value)
        if isinstance(parsed, list):
            return " • ".join(str(item) for item in parsed if item)
    except Exception:
        pass
    return field_value.strip()


def render(document: Document, chunks: list[Chunk], output_path: Path) -> None:
    """
    Render a professional two-column A4 study booklet.
    Features:
    - Title cover page with metadata
    - Table of contents mapping sections to start pages
    - 2-column layout with bold 14pt section headers
    - Definitions, formulas, terminology, examples sub-blocks
    - Light cornsilk callout boxes (#FFF8DC) for exam tips
    - Running headers and footers with timestamps and page numbers
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_target = output_path.with_suffix(".tmp.pdf")

    try:
        styles = getSampleStyleSheet()

        # Custom typography styles
        styles.add(ParagraphStyle(
            name="BookCoverTitle",
            parent=styles["Title"],
            alignment=TA_CENTER,
            fontSize=26,
            leading=32,
            textColor=colors.HexColor("#0F172A"),
            spaceAfter=12,
        ))
        styles.add(ParagraphStyle(
            name="CoverSubtitle",
            parent=styles["Normal"],
            alignment=TA_CENTER,
            fontSize=12,
            leading=16,
            textColor=colors.HexColor("#475569"),
            spaceAfter=24,
        ))
        styles.add(ParagraphStyle(
            name="CoverMeta",
            parent=styles["Normal"],
            alignment=TA_CENTER,
            fontSize=10,
            leading=15,
            textColor=colors.HexColor("#334155"),
            spaceAfter=6,
        ))
        styles.add(ParagraphStyle(
            name="TOCHeader",
            parent=styles["Heading1"],
            fontSize=16,
            leading=20,
            textColor=colors.HexColor("#0F172A"),
            spaceBefore=10,
            spaceAfter=12,
        ))
        styles.add(ParagraphStyle(
            name="TOCLine",
            parent=styles["Normal"],
            fontSize=9,
            leading=14,
            textColor=colors.HexColor("#1E293B"),
            spaceAfter=4,
        ))
        styles.add(ParagraphStyle(
            name="SectionHeader",
            parent=styles["Heading1"],
            fontSize=14,
            leading=17,
            fontName="Helvetica-Bold",
            textColor=colors.HexColor("#0F172A"),
            spaceBefore=10,
            spaceAfter=3,
        ))
        styles.add(ParagraphStyle(
            name="PageSpan",
            parent=styles["Normal"],
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#0284C7"),
            fontName="Helvetica-Bold",
            spaceAfter=4,
        ))
        styles.add(ParagraphStyle(
            name="FigureCaption",
            parent=styles["Normal"],
            fontSize=7,
            leading=9,
            textColor=colors.HexColor("#64748B"),
            alignment=TA_CENTER,
            spaceAfter=4,
        ))
        styles.add(ParagraphStyle(
            name="BodyStudy",
            parent=styles["Normal"],
            fontSize=8,
            leading=10.5,
            textColor=colors.HexColor("#1E293B"),
            spaceAfter=4,
        ))
        styles.add(ParagraphStyle(
            name="SubBlock",
            parent=styles["Normal"],
            fontSize=7.5,
            leading=9.5,
            textColor=colors.HexColor("#334155"),
            spaceAfter=3,
        ))
        styles.add(ParagraphStyle(
            name="CalloutText",
            parent=styles["Normal"],
            fontSize=8,
            leading=10.5,
            textColor=colors.HexColor("#78350F"),
            fontName="Helvetica",
        ))

        timestamp_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

        def header_footer(canvas: Any, doc: Any) -> None:
            canvas.saveState()
            if doc.page > 1:
                # Header
                canvas.setFont("Helvetica-Bold", 7.5)
                canvas.setFillColor(colors.HexColor("#475569"))
                canvas.drawString(18 * mm, A4[1] - 12 * mm, f"Lumen Study — {document.title[:45]}")
                canvas.drawRightString(A4[0] - 18 * mm, A4[1] - 12 * mm, f"Page {doc.page}")
                canvas.setStrokeColor(colors.HexColor("#E2E8F0"))
                canvas.setLineWidth(0.5)
                canvas.line(18 * mm, A4[1] - 14 * mm, A4[0] - 18 * mm, A4[1] - 14 * mm)

                # Footer
                canvas.setFont("Helvetica", 7)
                canvas.setFillColor(colors.HexColor("#64748B"))
                canvas.drawString(18 * mm, 10 * mm, "Local Study Material • Private & Local")
                canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Generated: {timestamp_str}")
                canvas.line(18 * mm, 13 * mm, A4[0] - 18 * mm, 13 * mm)
            canvas.restoreState()

        gutter = 6 * mm
        column_width = (A4[0] - 36 * mm - gutter) / 2
        frame_height = A4[1] - 38 * mm

        frames = [
            Frame(18 * mm, 18 * mm, column_width, frame_height, id="col_left", topPadding=4 * mm, bottomPadding=4 * mm),
            Frame(18 * mm + column_width + gutter, 18 * mm, column_width, frame_height, id="col_right", topPadding=4 * mm, bottomPadding=4 * mm),
        ]

        doc = BaseDocTemplate(
            str(temp_target),
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
        )
        doc.addPageTemplates([PageTemplate(id="booklet", frames=frames, onPage=header_footer)])

        story: list[Any] = []

        # 1. Cover Page
        source_filename = Path(document.source_path).name if document.source_path else "Source Document"
        story.append(Spacer(1, 40 * mm))
        story.append(Paragraph(_safe(document.title), styles["BookCoverTitle"]))
        story.append(Paragraph("Compact Local AI Study Booklet", styles["CoverSubtitle"]))
        story.append(Spacer(1, 10 * mm))
        story.append(Paragraph(f"<b>Source:</b> {_safe(source_filename)}", styles["CoverMeta"]))
        story.append(Paragraph(f"<b>Length:</b> {document.page_count} pages • {len(chunks)} study chunks", styles["CoverMeta"]))
        story.append(Paragraph(f"<b>Generated:</b> {timestamp_str}", styles["CoverMeta"]))
        story.append(Paragraph("<b>Privacy:</b> 100% Offline • Zero Cloud Dependencies", styles["CoverMeta"]))
        story.append(PageBreak())

        # 2. Table of Contents
        story.append(Paragraph("Table of Contents", styles["TOCHeader"]))
        seen_sections: dict[str, int] = {}
        for chunk in chunks:
            sec_name = chunk.section.strip() or "Untitled Section"
            if sec_name not in seen_sections:
                seen_sections[sec_name] = chunk.page_start

        for idx, (sec_name, p_start) in enumerate(seen_sections.items(), start=1):
            story.append(
                Paragraph(
                    f"<b>{idx}.</b> {_safe(sec_name)} <font color='#64748B'>(Page {p_start})</font>",
                    styles["TOCLine"],
                )
            )
        story.append(PageBreak())

        # 3. Body Chunks in 2-Column Format
        visual_dir = settings.data_dir / "cache" / "pdf-visuals" / document.id
        try:
            visual_manifest = json.loads((visual_dir / "visuals.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError):
            visual_manifest = []
        if not isinstance(visual_manifest, list):
            visual_manifest = []
        rendered_visuals: set[str] = set()
        for chunk in chunks:
            elements: list[Any] = []

            # 14pt Section Header
            elements.append(Paragraph(_safe(chunk.section), styles["SectionHeader"]))

            # Page span
            span_text = (
                f"Page {chunk.page_start}"
                if chunk.page_start == chunk.page_end
                else f"Pages {chunk.page_start}–{chunk.page_end}"
            )
            elements.append(Paragraph(span_text, styles["PageSpan"]))

            # Summary paragraph
            summary_content = (chunk.summary or chunk.source_text).strip()
            # Clean formatting markers
            clean_summary = _safe(summary_content.replace("**", ""))
            elements.append(Paragraph(clean_summary, styles["BodyStudy"]))

            # Include extracted source figures next to the notes they illustrate.
            # Each figure appears once even when adjacent text chunks overlap pages.
            for visual in visual_manifest:
                try:
                    page_number = int(visual.get("page", "0"))
                    filename = str(visual.get("file", ""))
                    image_path = visual_dir / filename
                    if not filename or filename in rendered_visuals or not (chunk.page_start <= page_number <= chunk.page_end):
                        continue
                    if not image_path.is_file() or image_path.parent != visual_dir:
                        continue
                    figure = Image(str(image_path))
                    figure._restrictSize(column_width - 8 * mm, 58 * mm)
                    elements.append(Spacer(1, 1 * mm))
                    elements.append(figure)
                    caption = f"Figure from page {page_number}"
                    description = str(visual.get("description", "")).strip()
                    if description:
                        caption += f" — {description[:220]}"
                    elements.append(Paragraph(_safe(caption), styles["FigureCaption"]))
                    rendered_visuals.add(filename)
                except (ValueError, OSError, TypeError) as exc:
                    logger.debug("Skipping extracted PDF figure: %s", exc)

            # Sub-blocks: definitions, formulas, terminology, examples
            defs_str = _format_list_field(chunk.definitions)
            if defs_str:
                elements.append(Paragraph(f"<b>Definitions:</b> {_safe(defs_str)}", styles["SubBlock"]))

            formulas_str = _format_list_field(chunk.formulas)
            if formulas_str:
                elements.append(Paragraph(f"<b>Formulas:</b> {_safe(formulas_str)}", styles["SubBlock"]))

            terms_str = _format_list_field(chunk.terminology)
            if terms_str:
                elements.append(Paragraph(f"<b>Terminology:</b> {_safe(terms_str)}", styles["SubBlock"]))

            examples_str = _format_list_field(chunk.examples)
            if examples_str:
                elements.append(Paragraph(f"<b>Examples:</b> {_safe(examples_str)}", styles["SubBlock"]))

            # Callout Box for Exam Tips or Important reminders
            exam_tips_str = _format_list_field(chunk.exam_tips)
            is_important = any(kw in summary_content.lower() for kw in ("important", "remember", "exam tip", "key takeaway"))

            if exam_tips_str or is_important:
                callout_body = exam_tips_str if exam_tips_str else "Key Exam Tip: Review core concepts and definitions from this section."
                callout_p = Paragraph(f"<b>Tip / Remember:</b> {_safe(callout_body)}", styles["CalloutText"])
                callout_table = Table([[callout_p]], colWidths=[column_width - 2 * mm])
                callout_table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF8DC")),  # Cornsilk
                    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#D4AF37")),      # Thin golden border
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ]))
                elements.append(Spacer(1, 2 * mm))
                elements.append(callout_table)

            elements.append(Spacer(1, 4 * mm))
            story.append(KeepTogether(elements))

        # Build PDF
        doc.build(story)

        # Atomically replace final file
        if temp_target.exists():
            temp_target.replace(output_path)
            logger.info("Study notes PDF rendered successfully: %s", output_path)

    except Exception as exc:
        logger.error("Failed to render study booklet PDF: %s", exc, exc_info=True)
        if temp_target.exists():
            temp_target.unlink(missing_ok=True)
        if output_path.exists():
            output_path.unlink(missing_ok=True)
        raise
