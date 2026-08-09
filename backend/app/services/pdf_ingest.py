from pathlib import Path
import fitz
from sqlalchemy.orm import Session
from ..config import settings
from ..models import Document, Chunk


def extract_pages(path: str):
    doc = fitz.open(path)
    for number, page in enumerate(doc, 1):
        yield number, page.get_text("text")


def make_chunks(path: str) -> list[dict]:
    chunks, buffer, start_page, last_page = [], "", 1, 1
    for page, text in extract_pages(path):
        cleaned = " ".join(text.split())
        if not cleaned:
            continue
        if not buffer:
            start_page = page
        buffer += f"\n{cleaned}"
        last_page = page
        if len(buffer) >= settings.chunk_size:
            chunks.append({"page_start": start_page, "page_end": last_page, "section": _section(buffer), "source_text": buffer.strip()})
            overlap = buffer[-settings.chunk_overlap:]
            buffer = overlap
            start_page = page
    if buffer.strip():
        chunks.append({"page_start": start_page, "page_end": last_page, "section": _section(buffer), "source_text": buffer.strip()})
    return chunks


def _section(text: str) -> str:
    first = text.split("\n", 1)[0].strip()
    return first[:180] if 3 <= len(first) <= 180 else "General"


def ingest_pdf(db: Session, document: Document):
    records = make_chunks(document.source_path)
    existing = {c.page_start for c in document.chunks}
    for record in records:
        if record["page_start"] not in existing:
            db.add(Chunk(document_id=document.id, **record))
    db.commit()
