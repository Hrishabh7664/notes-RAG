from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select
from .config import settings
from .db import SessionLocal
from .models import Chunk, Document, Job
from .services.pdf_ingest import ingest_pdf
from .services.ollama import summarize
from .services.rag import index_document
from .services.render_pdf import build_study_pdf

pool = ThreadPoolExecutor(max_workers=settings.max_workers)


def submit(document_id: int, job_id: int):
    pool.submit(run, document_id, job_id)


def run(document_id: int, job_id: int):
    db = SessionLocal()
    job = db.get(Job, job_id); document = db.get(Document, document_id)
    try:
        job.status = document.status = "processing"; job.message = "Extracting PDF text"; db.commit()
        ingest_pdf(db, document)
        # ingest_pdf inserts rows directly, so the relationship collection may
        # still be stale after its commit. Reload from the database before
        # generating summaries and rendering the study PDF.
        chunks = db.scalars(select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.id)).all()
        if not chunks:
            raise ValueError("No selectable text was found in the PDF. Scanned PDFs need OCR.")
        total = max(len(chunks), 1)
        for position, chunk in enumerate(chunks, 1):
            if not chunk.summary:
                chunk.summary = summarize(chunk.source_text)
                db.commit()
            job.progress = int(position / total * 70); document.progress = job.progress; job.message = f"Summarizing chunk {position}/{total}"; db.commit()
        output = settings.storage_dir / "output" / f"document-{document_id}.pdf"
        build_study_pdf(document, list(document.chunks), output)
        job.progress = document.progress = 90; job.message = "Study PDF ready; creating search index"; db.commit()
        try:
            index_document(db, document_id)
            job.message = "Study PDF and search index ready"
        except Exception as exc:
            # Notes are still useful when local embedding dependencies fail.
            # Keep the generated PDF available and surface the degraded mode.
            job.message = f"Study PDF ready; search index unavailable: {exc}"
        job.progress = document.progress = 100; job.status = document.status = "complete"; db.commit()
    except Exception as exc:
        job.status = document.status = "failed"; job.error = str(exc); job.message = "Processing failed"; db.commit()
    finally:
        db.close()
