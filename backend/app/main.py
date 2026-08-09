from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from .config import settings
from .db import init_db, SessionLocal
from .models import Document, Job
from .jobs import submit
from .services.rag import answer

app = FastAPI(title="Local Study Material Generator", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def startup():
    init_db()


@app.get("/api/health")
def health():
    return {"status": "ok", "local": True, "model": settings.ollama_model}


@app.post("/api/documents/upload")
async def upload(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported in the MVP")
    db = SessionLocal()
    try:
        safe_name = Path(file.filename).name
        target = settings.storage_dir / "uploads" / safe_name
        target.write_bytes(await file.read())
        document = Document(title=Path(safe_name).stem, source_path=str(target), status="queued")
        db.add(document); db.commit(); db.refresh(document)
        job = Job(document_id=document.id); db.add(job); db.commit(); db.refresh(job)
        submit(document.id, job.id)
        return {"document_id": document.id, "job_id": job.id, "status": "queued"}
    finally:
        db.close()


@app.get("/api/jobs/{job_id}")
def get_job(job_id: int):
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if not job: raise HTTPException(404, "Job not found")
        return {"id": job.id, "document_id": job.document_id, "status": job.status, "progress": job.progress, "message": job.message, "error": job.error}
    finally: db.close()


@app.get("/api/documents")
def documents():
    db = SessionLocal()
    try:
        return [{"id": d.id, "title": d.title, "status": d.status, "progress": d.progress, "source_type": d.source_type} for d in db.scalars(select(Document).order_by(Document.created_at.desc())).all()]
    finally: db.close()


@app.get("/api/documents/{document_id}/notes.pdf")
def notes(document_id: int):
    db = SessionLocal(); document = db.get(Document, document_id); db.close()
    path = settings.storage_dir / "output" / f"document-{document_id}.pdf"
    if not document or not path.exists(): raise HTTPException(404, "Notes are not ready")
    return FileResponse(path, media_type="application/pdf", filename=f"{document.title}-study-notes.pdf")


class Question(BaseModel):
    question: str
    document_id: int | None = None


@app.post("/api/ask")
def ask(payload: Question):
    db = SessionLocal()
    try: return answer(db, payload.question, payload.document_id)
    finally: db.close()
