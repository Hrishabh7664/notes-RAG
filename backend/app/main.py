"""FastAPI application for Lumen Study."""
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import AsyncGenerator
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import init_db, SessionLocal
from .models import Document, Job
from .jobs import enqueue, mark_interrupted_jobs_failed
from .services.ollama import is_available as is_ollama_available
from .services.embeddings import is_available as is_embeddings_available
from .services.rag import answer_question

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Database Session Dependency
# ---------------------------------------------------------------------------
def get_db() -> Session:
    """Dependency providing a transactional database session."""
    db = SessionLocal()
    try:
        return db
    finally:
        pass


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: str
    local: bool
    model: str
    ollama_online: bool
    embeddings_ready: bool


class UploadResponse(BaseModel):
    document_id: str
    job_id: str
    status: str


class JobResponse(BaseModel):
    id: str
    document_id: str
    status: str
    progress: int
    message: str
    error: str | None = None


class DocumentSummary(BaseModel):
    id: str
    title: str
    status: str
    progress: int
    page_count: int
    source_type: str
    warning: str | None = None
    created_at: datetime


class DocumentDetail(BaseModel):
    id: str
    title: str
    status: str
    progress: int
    page_count: int
    source_type: str
    warning: str | None = None
    chunk_count: int
    sections: list[str]
    created_at: datetime


class QuestionRequest(BaseModel):
    question: str = Field(..., min_length=1)
    document_id: str | None = None


class SourceCitation(BaseModel):
    chunk_id: str
    document_id: str
    section: str
    pages: str
    page_start: int
    page_end: int
    score: float


class AskResponse(BaseModel):
    answer: str
    sources: list[SourceCitation]
    citations: list[str]
    grounded: bool


# ---------------------------------------------------------------------------
# Lifespan / Startup
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Execute startup and shutdown lifecycle hooks."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    logger.info("Initializing Lumen Study backend...")
    init_db()
    mark_interrupted_jobs_failed()
    logger.info("Lumen Study ready.")
    yield


app = FastAPI(
    title="Lumen Study API",
    version="0.2.0",
    description="Offline-first, privacy-preserving study assistant and RAG engine.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# API Routes
# ---------------------------------------------------------------------------
@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Check system health and readiness of local Ollama and embedding services."""
    ollama_ready = is_ollama_available()
    embed_ready = is_embeddings_available()
    return HealthResponse(
        status="ok",
        local=True,
        model=settings.ollama_model,
        ollama_online=ollama_ready,
        embeddings_ready=embed_ready,
    )


@app.post("/api/documents/upload", response_model=UploadResponse)
async def upload(file: UploadFile = File(...)) -> UploadResponse:
    """Upload a PDF study document and initiate asynchronous ingestion."""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    db = SessionLocal()
    try:
        safe_name = Path(file.filename).name
        target_path = settings.data_dir / "uploads" / safe_name
        target_path.parent.mkdir(parents=True, exist_ok=True)
        content = await file.read()
        target_path.write_bytes(content)

        document = Document(
            title=Path(safe_name).stem,
            source_path=str(target_path),
            source_type="pdf",
            status="queued",
            progress=0,
        )
        db.add(document)
        db.commit()
        db.refresh(document)

        job_id = enqueue(document.id)

        return UploadResponse(
            document_id=document.id,
            job_id=job_id,
            status="queued",
        )
    finally:
        db.close()


@app.get("/api/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: str) -> JobResponse:
    """Retrieve the progress and status of a processing job."""
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        return JobResponse(
            id=job.id,
            document_id=job.document_id,
            status=job.status,
            progress=job.progress,
            message=job.message,
            error=job.error,
        )
    finally:
        db.close()


@app.get("/api/documents", response_model=list[DocumentSummary])
def list_documents() -> list[DocumentSummary]:
    """List all documents stored in the local study library."""
    db = SessionLocal()
    try:
        docs = db.scalars(select(Document).order_by(Document.created_at.desc())).all()
        return [
            DocumentSummary(
                id=d.id,
                title=d.title,
                status=d.status,
                progress=d.progress,
                page_count=d.page_count,
                source_type=d.source_type,
                warning=d.warning,
                created_at=d.created_at,
            )
            for d in docs
        ]
    finally:
        db.close()


@app.get("/api/documents/{document_id}", response_model=DocumentDetail)
def get_document(document_id: str) -> DocumentDetail:
    """Retrieve detailed metadata for a single document including sections and chunk count."""
    db = SessionLocal()
    try:
        doc = db.get(Document, document_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")

        distinct_sections = list(dict.fromkeys(c.section for c in doc.chunks if c.section))

        return DocumentDetail(
            id=doc.id,
            title=doc.title,
            status=doc.status,
            progress=doc.progress,
            page_count=doc.page_count,
            source_type=doc.source_type,
            warning=doc.warning,
            chunk_count=len(doc.chunks),
            sections=distinct_sections,
            created_at=doc.created_at,
        )
    finally:
        db.close()


@app.get("/api/documents/{document_id}/notes.pdf")
def get_notes_pdf(document_id: str) -> FileResponse:
    """Download or view the generated 2-column study booklet PDF."""
    db = SessionLocal()
    try:
        doc = db.get(Document, document_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")

        pdf_path = settings.output_dir / f"document-{document_id}.pdf"
        if not pdf_path.exists():
            raise HTTPException(
                status_code=404,
                detail="Study notes PDF is not ready yet. Check job status.",
            )

        safe_title = "".join(c for c in doc.title if c.isalnum() or c in ("-", "_", " ")).strip()
        filename = f"{safe_title or 'document'}-study-notes.pdf"

        return FileResponse(
            path=pdf_path,
            media_type="application/pdf",
            filename=filename,
        )
    finally:
        db.close()


@app.post("/api/ask", response_model=AskResponse)
def ask(payload: QuestionRequest) -> AskResponse:
    """Query the local study library or a specific document using grounded RAG."""
    db = SessionLocal()
    try:
        result = answer_question(
            db=db,
            question=payload.question,
            document_id=payload.document_id,
        )
        return AskResponse(**result)
    finally:
        db.close()
