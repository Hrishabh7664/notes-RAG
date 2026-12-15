"""PDF ingestion and page-aware chunking service."""
import logging
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import pymupdf as fitz  # type: ignore[import-untyped]
from sqlalchemy.orm import Session
from ..config import settings
from ..models import Document, Chunk
from .ollama import describe_pdf_figure

logger = logging.getLogger(__name__)


@dataclass
class Page:
    """Represents a single extracted page from a PDF."""
    number: int
    text: str
    visuals: list[dict[str, str]] = field(default_factory=list)


@dataclass
class ChunkData:
    """Represents a chunk of text bounded by page references."""
    chunk_index: int
    page_start: int
    page_end: int
    section: str
    source_text: str


def _extract_section(text: str) -> str:
    """
    Extract a section title from chunk text using heuristics.
    Takes the first non-empty line of the chunk that is < 80 chars and
    starts with a capital letter or a numbering pattern (1., 1.1, Chapter, Section).
    Falls back to 'Untitled Section'.
    """
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if not lines:
        return "Untitled Section"

    first_line = lines[0].strip("#-* ")
    if len(first_line) < 80:
        pattern = re.compile(r"^(?:[0-9]+(?:\.[0-9]+)*\b|Chapter\b|Section\b|[A-Z])")
        if pattern.search(first_line):
            return first_line

    return "Untitled Section"


_section = _extract_section


def _page_visuals(page: Any, page_number: int, visual_dir: Path, total_limit: int) -> list[dict[str, str]]:
    """Save meaningful embedded images and vector diagrams from a page."""
    candidates: list[tuple[bytes, str]] = []
    try:
        for block in page.get_text("dict").get("blocks", []):
            if block.get("type") == 1 and block.get("image"):
                candidates.append((bytes(block["image"]), "image"))
                if len(candidates) >= 2:
                    break
    except Exception as exc:
        logger.debug("Could not inspect PDF image blocks on page %d: %s", page_number, exc)

    # Vector diagrams have no embedded image bytes. Render the drawings' bounded
    # area so they can be understood by a local vision model and included in notes.
    if len(candidates) < 2:
        try:
            drawings = page.get_drawings()
            rects = [drawing.get("rect") for drawing in drawings if drawing.get("rect")]
            if len(rects) >= 8:
                bounds = rects[0]
                for rect in rects[1:]:
                    bounds |= rect
                page_rect = page.rect
                area_ratio = (bounds.width * bounds.height) / max(1, page_rect.width * page_rect.height)
                if 0.04 <= area_ratio <= 0.85:
                    pixmap = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), clip=bounds, alpha=False)
                    candidates.append((pixmap.tobytes("png"), "diagram"))
        except Exception as exc:
            logger.debug("Could not render PDF vector diagram on page %d: %s", page_number, exc)

    saved: list[dict[str, str]] = []
    for index, (image_data, kind) in enumerate(candidates[:total_limit], start=1):
        try:
            pixmap = fitz.Pixmap(image_data)
            if pixmap.width < 100 or pixmap.height < 70 or pixmap.width * pixmap.height > 16_000_000:
                continue
            if pixmap.n > 3:
                pixmap = fitz.Pixmap(fitz.csRGB, pixmap)
            png_data = pixmap.tobytes("png")
            filename = f"page-{page_number:04d}-figure-{index}.png"
            (visual_dir / filename).write_bytes(png_data)
            description = describe_pdf_figure(png_data)
            saved.append({"page": str(page_number), "kind": kind, "file": filename, "description": description or ""})
        except Exception as exc:
            logger.debug("Could not process PDF figure on page %d: %s", page_number, exc)
    return saved


def extract_pages(path: str, visual_dir: Path | None = None) -> list[Page]:
    """Extract page text and, when possible, visual descriptions and image assets."""
    doc = fitz.open(path)
    pages: list[Page] = []
    try:
        all_visuals: list[dict[str, str]] = []
        for number, page in enumerate(doc, start=1):
            text = str(page.get_text("text") or "").strip()
            visuals: list[dict[str, str]] = []
            if visual_dir is not None and len(all_visuals) < 12:
                visual_dir.mkdir(parents=True, exist_ok=True)
                visuals = _page_visuals(page, number, visual_dir, min(2, 12 - len(all_visuals)))
                all_visuals.extend(visuals)
                for figure in visuals:
                    if figure["description"]:
                        text += f"\n\n[Figure on page {number}: {figure['description']}]"
                if visuals and not any(figure["description"] for figure in visuals):
                    text += f"\n\n[This page contains a diagram or image; see the figure included with the study notes.]"
            pages.append(Page(number=number, text=text, visuals=visuals))
        if visual_dir is not None:
            (visual_dir / "visuals.json").write_text(json.dumps(all_visuals, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        doc.close()
    return pages


def chunk_pages(
    pages: list[Page],
    chunk_size: int = settings.chunk_size,
    chunk_overlap: int = settings.chunk_overlap,
) -> list[ChunkData]:
    """
    Slide window over page texts without merging non-adjacent pages.
    Preserves exact page_start and page_end for every chunk.
    """
    chunks: list[ChunkData] = []
    chunk_index = 0

    current_buffer = ""
    buffer_start_page = 1
    buffer_last_page = 1

    for page in pages:
        cleaned_page_text = " ".join(page.text.split())
        if not cleaned_page_text:
            continue

        # If pages are not adjacent, flush previous buffer first
        if current_buffer and page.number > buffer_last_page + 1:
            chunks.append(
                ChunkData(
                    chunk_index=chunk_index,
                    page_start=buffer_start_page,
                    page_end=buffer_last_page,
                    section=_extract_section(current_buffer),
                    source_text=current_buffer.strip(),
                )
            )
            chunk_index += 1
            current_buffer = ""

        if not current_buffer:
            buffer_start_page = page.number
            current_buffer = cleaned_page_text
        else:
            current_buffer += f"\n\n{cleaned_page_text}"

        buffer_last_page = page.number

        # Emit chunks while buffer exceeds target chunk size
        while len(current_buffer) >= chunk_size:
            # Look for a clean sentence or newline break near chunk_size
            cut_point = chunk_size
            possible_break = current_buffer.rfind(". ", chunk_size - 200, chunk_size + 100)
            if possible_break != -1:
                cut_point = possible_break + 1

            chunk_text = current_buffer[:cut_point].strip()
            chunks.append(
                ChunkData(
                    chunk_index=chunk_index,
                    page_start=buffer_start_page,
                    page_end=buffer_last_page,
                    section=_extract_section(chunk_text),
                    source_text=chunk_text,
                )
            )
            chunk_index += 1

            # Retain overlap
            current_buffer = current_buffer[max(0, cut_point - chunk_overlap):].strip()
            # Overlap carries forward from the current page span
            buffer_start_page = buffer_last_page

    # Emit final remaining buffer
    if current_buffer.strip():
        chunks.append(
            ChunkData(
                chunk_index=chunk_index,
                page_start=buffer_start_page,
                page_end=buffer_last_page,
                section=_extract_section(current_buffer),
                source_text=current_buffer.strip(),
            )
        )

    return chunks


def ingest_pdf(db: Session, document: Document) -> list[Chunk]:
    """Extract pages, chunk text, and persist Chunk rows for a Document."""
    visual_dir = settings.data_dir / "cache" / "pdf-visuals" / document.id
    pages = extract_pages(document.source_path, visual_dir)
    document.page_count = len(pages)

    chunk_records = chunk_pages(
        pages,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )

    created_chunks: list[Chunk] = []
    for rec in chunk_records:
        chunk = Chunk(
            document_id=document.id,
            chunk_index=rec.chunk_index,
            page_start=rec.page_start,
            page_end=rec.page_end,
            section=rec.section,
            source_text=rec.source_text,
        )
        db.add(chunk)
        created_chunks.append(chunk)

    db.commit()
    return created_chunks
