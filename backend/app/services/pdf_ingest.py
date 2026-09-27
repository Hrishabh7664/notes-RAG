"""PDF ingestion and page-aware chunking service."""
import logging
import re
from dataclasses import dataclass
from typing import Any
import pymupdf as fitz  # type: ignore[import-untyped]
from sqlalchemy.orm import Session
from ..config import settings
from ..models import Document, Chunk

logger = logging.getLogger(__name__)


@dataclass
class Page:
    """Represents a single extracted page from a PDF."""
    number: int
    text: str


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

    pattern = re.compile(r"^(?:[0-9]+(?:\.[0-9]+)*\b|Chapter\b|Section\b|[A-Z])", re.IGNORECASE)

    for line in lines[:5]:
        if len(line) < 80 and pattern.search(line):
            # Clean up trailing punctuation if any
            clean_line = line.strip("#-* ")
            if clean_line and (clean_line[0].isupper() or clean_line[0].isdigit()):
                return clean_line

    return "Untitled Section"


def extract_pages(path: str) -> list[Page]:
    """Extract text page-by-page preserving 1-indexed page boundaries."""
    doc = fitz.open(path)
    pages: list[Page] = []
    try:
        for number, page in enumerate(doc, start=1):
            text = str(page.get_text("text") or "").strip()
            pages.append(Page(number=number, text=text))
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
    pages = extract_pages(document.source_path)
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
