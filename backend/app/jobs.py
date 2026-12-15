"""Asynchronous background job worker with progress tracking and restart recovery."""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select
from .config import settings
from .db import SessionLocal
from .models import Chunk, Document, Job
from .services.pdf_ingest import ingest_pdf
from .services.ollama import summarize_chunk, is_available
from .services.rag import index_document
from .services.render_pdf import render

logger = logging.getLogger(__name__)

pool = ThreadPoolExecutor(max_workers=settings.max_workers)


def enqueue(document_id: str) -> str:
    """Create a new Job record, submit it to the worker pool, and return the job id."""
    db = SessionLocal()
    try:
        job = Job(document_id=document_id, status="queued", progress=0, message="Queued")
        db.add(job)
        db.commit()
        db.refresh(job)
        job_id = job.id
        submit(document_id, job_id)
        return job_id
    finally:
        db.close()


def submit(document_id: str, job_id: str) -> None:
    """Submit the document processing task to the worker pool."""
    pool.submit(run, document_id, job_id)


def mark_interrupted_jobs_failed() -> None:
    """
    Recover from abnormal server restarts.
    Any jobs or documents left in 'processing' or 'queued' state are marked 'failed'.
    """
    db = SessionLocal()
    try:
        interrupted_jobs = db.scalars(
            select(Job).where(Job.status.in_(["processing", "queued"]))
        ).all()
        for job in interrupted_jobs:
            job.status = "failed"
            job.error = "interrupted by restart"
            job.message = "interrupted by restart"
            logger.info("Marked interrupted job %s as failed", job.id)

        interrupted_docs = db.scalars(
            select(Document).where(Document.status.in_(["processing", "queued"]))
        ).all()
        for doc in interrupted_docs:
            doc.status = "failed"
            doc.warning = "interrupted by restart"
            logger.info("Marked interrupted document %s as failed", doc.id)

        if interrupted_jobs or interrupted_docs:
            db.commit()
    except Exception as exc:
        logger.exception("Failed to mark interrupted jobs as failed during startup: %s", exc)
        db.rollback()
    finally:
        db.close()


def reindex_completed_documents() -> None:
    """Queue completed documents that have not yet received vector embeddings."""
    db = SessionLocal()
    try:
        document_ids = list(
            db.scalars(
                select(Chunk.document_id)
                .join(Document, Document.id == Chunk.document_id)
                .where(Document.status == "complete", Chunk.embedding_json.is_(None))
                .distinct()
            ).all()
        )
    finally:
        db.close()

    for document_id in document_ids:
        pool.submit(_reindex_document, document_id)


def _reindex_document(document_id: str) -> None:
    """Index a completed document without changing its note-generation status."""
    db = SessionLocal()
    try:
        document = db.get(Document, document_id)
        if not document:
            return
        index_document(db, document_id)
        if document.warning and "Search index unavailable:" in document.warning:
            remaining_warnings = [
                warning.strip()
                for warning in document.warning.split("|")
                if "Search index unavailable:" not in warning
            ]
            document.warning = " | ".join(remaining_warnings) or None
            db.commit()
        logger.info("Rebuilt the vector index for document %s", document_id)
    except Exception as exc:
        logger.warning("Could not rebuild the vector index for document %s: %s", document_id, exc)
        db.rollback()
    finally:
        db.close()


def run(document_id: str, job_id: str) -> None:
    """
    Execute full study notes generation pipeline:
    1. Extract PDF text & boundaries (5%)
    2. Hierarchical chunk summarization with local Ollama (5-85%)
    3. Sentence-transformer embedding generation (90%)
    4. Two-column ReportLab study booklet rendering (100%)
    Supports offline-safe degradation when local services are unavailable.
    """
    db = SessionLocal()
    job = db.get(Job, job_id)
    document = db.get(Document, document_id)

    if not job or not document:
        logger.error("Job %s or Document %s not found in database", job_id, document_id)
        db.close()
        return

    try:
        logger.info("Starting processing for document %s (job %s)", document_id, job_id)
        job.status = document.status = "processing"
        job.progress = document.progress = 2
        job.message = "Extracting PDF text and boundaries"
        db.commit()

        # Step 1: Text extraction and page-aware chunking
        ingest_pdf(db, document)
        chunks = list(
            db.scalars(
                select(Chunk)
                .where(Chunk.document_id == document_id)
                .order_by(Chunk.chunk_index)
            ).all()
        )

        if not chunks:
            raise ValueError("No selectable text was found in the PDF. Scanned PDFs need OCR.")

        job.progress = document.progress = 5
        job.message = f"Extracted {len(chunks)} chunks from {document.page_count} pages"
        db.commit()

        # Step 2: Structured Chunk Summarization (5% -> 85%)
        ollama_online = is_available()
        if not ollama_online:
            warning_msg = "Local Ollama LLM is unavailable; study booklet rendered with source excerpts."
            document.warning = warning_msg
            logger.warning("Document %s: Ollama is unavailable. Degrading gracefully to source excerpts.", document_id)

        total_chunks = len(chunks)
        for idx, chunk in enumerate(chunks, start=1):
            if not chunk.summary:
                if ollama_online:
                    try:
                        notes = summarize_chunk(chunk.source_text)
                        chunk.summary = notes.get("summary")
                        chunk.definitions = json.dumps(notes.get("definitions") or [])
                        chunk.formulas = json.dumps(notes.get("formulas") or [])
                        chunk.terminology = json.dumps(notes.get("terminology") or [])
                        chunk.examples = json.dumps(notes.get("examples") or [])
                        chunk.exam_tips = json.dumps(notes.get("exam_tips") or [])
                    except Exception as chunk_exc:
                        logger.warning("Chunk %d summarization error: %s. Using fallback excerpt.", idx, chunk_exc)
                        chunk.summary = chunk.source_text[:400]
                else:
                    chunk.summary = chunk.source_text[:400]
                db.commit()

            # Linear progress between 5% and 85%
            job.progress = document.progress = 5 + int((idx / total_chunks) * 80)
            job.message = f"Summarizing chunk {idx}/{total_chunks}"
            db.commit()

        # Step 3: Embeddings & Vector Search Indexing (90%)
        job.progress = document.progress = 90
        job.message = "Creating search index"
        db.commit()

        try:
            index_document(db, document_id)
            logger.info("Search index generated for document %s", document_id)
        except Exception as embed_exc:
            embed_warning = f"Search index unavailable: {embed_exc}"
            logger.warning("Document %s: %s", document_id, embed_warning)
            if document.warning:
                document.warning += f" | {embed_warning}"
            else:
                document.warning = embed_warning

        # Step 4: Render Study Booklet PDF (100%)
        output_pdf_path = settings.output_dir / f"document-{document_id}.pdf"
        job.message = "Rendering study booklet PDF"
        db.commit()

        render(document, chunks, output_pdf_path)

        job.progress = document.progress = 100
        job.status = document.status = "complete"
        if document.warning:
            job.message = f"Complete (degraded mode): {document.warning}"
        else:
            job.message = "Study notes PDF and search index ready"
        db.commit()
        logger.info("Pipeline completed successfully for document %s", document_id)

    except Exception as exc:
        logger.exception("Job %s failed for document %s: %s", job_id, document_id, exc)
        job.status = document.status = "failed"
        job.error = str(exc)
        job.message = f"Processing failed: {exc}"
        db.commit()
    finally:
        db.close()
