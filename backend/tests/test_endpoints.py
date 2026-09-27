"""Integration tests for FastAPI endpoints with fixture PDF and mock worker."""
import io
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.main import app
from app.db import init_db, SessionLocal
from app.models import Document, Chunk, Job
from app.jobs import run


@pytest.fixture(scope="session", autouse=True)
def setup_database():
    """Ensure database tables are created for testing."""
    init_db()


@pytest.fixture
def sample_pdf_bytes() -> bytes:
    """Generate a valid multi-page PDF in memory using ReportLab."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)

    # Page 1
    c.drawString(100, 750, "Chapter 1: Foundations of Quantum Physics")
    c.drawString(100, 720, "Quantum mechanics describes nature at the scale of atoms and subatomic particles.")
    c.drawString(100, 700, "Planck constant h is fundamental to quantum theory: E = h * f.")
    c.drawString(100, 680, "Important: Energy is quantized in discrete packets called photons.")
    c.showPage()

    # Page 2
    c.drawString(100, 750, "Chapter 2: Wave Particle Duality")
    c.drawString(100, 720, "De Broglie hypothesized that all matter exhibits wave-like properties.")
    c.drawString(100, 700, "Wavelength lambda = h / p where p is momentum.")
    c.drawString(100, 680, "Exam Tip: Double slit experiments demonstrate interference of single electrons.")
    c.showPage()

    c.save()
    buffer.seek(0)
    return buffer.read()


@pytest.fixture
def client():
    return TestClient(app)


def test_health_endpoint(client):
    """Verify /api/health reports system status and readiness."""
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["local"] is True
    assert "model" in data
    assert "ollama_online" in data
    assert "embeddings_ready" in data


def test_upload_and_pipeline_happy_path(client, sample_pdf_bytes, tmp_path):
    """
    Test full end-to-end flow:
    1. Upload PDF
    2. Execute pipeline job
    3. Verify Document and Chunks in database
    4. Verify study booklet notes.pdf is generated and downloadable
    5. Query document via /api/ask
    """
    files = {"file": ("quantum_notes.pdf", sample_pdf_bytes, "application/pdf")}

    with patch("app.jobs.submit") as mock_submit:
        upload_res = client.post("/api/documents/upload", files=files)
        assert upload_res.status_code == 200
        upload_data = upload_res.json()
        doc_id = upload_data["document_id"]
        job_id = upload_data["job_id"]
        assert doc_id
        assert job_id

    # Execute the job synchronously with mock Ollama output and real embedding
    mock_notes = {
        "summary": "Quantum mechanics describes atomic behavior and quantization of energy.",
        "definitions": ["Photon: Quantum of electromagnetic radiation"],
        "formulas": ["E = h * f", "lambda = h / p"],
        "terminology": ["Wave-particle duality", "Planck constant"],
        "examples": ["Double slit experiment"],
        "exam_tips": ["Energy is emitted in discrete packets."],
    }

    # Mock embedding to run fully offline with 384-dim normalized vectors
    def synthetic_embed(texts, batch_size=32):
        import numpy as np
        return np.ones((len(texts), 384), dtype=np.float32) / np.sqrt(384)

    def synthetic_embed_one(text):
        import numpy as np
        return (np.ones(384, dtype=np.float32) / np.sqrt(384)).tolist()

    with patch("app.jobs.is_available", return_value=True), \
         patch("app.jobs.summarize_chunk", return_value=mock_notes), \
         patch("app.services.rag.embed", side_effect=synthetic_embed), \
         patch("app.services.rag.embed_one", side_effect=synthetic_embed_one), \
         patch("app.services.embeddings.embed", side_effect=synthetic_embed), \
         patch("app.services.embeddings.embed_one", side_effect=synthetic_embed_one):
        run(doc_id, job_id)

    # Verify job status
    job_res = client.get(f"/api/jobs/{job_id}")
    assert job_res.status_code == 200
    job_data = job_res.json()
    assert job_data["status"] == "complete"
    assert job_data["progress"] == 100

    # Verify document detail endpoint
    doc_res = client.get(f"/api/documents/{doc_id}")
    assert doc_res.status_code == 200
    doc_detail = doc_res.json()
    assert doc_detail["id"] == doc_id
    assert doc_detail["status"] == "complete"
    assert doc_detail["chunk_count"] > 0
    assert len(doc_detail["sections"]) > 0

    # Verify notes.pdf download endpoint
    pdf_res = client.get(f"/api/documents/{doc_id}/notes.pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert len(pdf_res.content) > 1000  # Non-trivial PDF generated

    # Verify /api/ask endpoint scoped to document
    with patch("app.services.rag.generate", return_value="Energy is quantized as E = h * f [Pages 1-2]."), \
         patch("app.services.rag.embed_one", side_effect=synthetic_embed_one):
        ask_res = client.post("/api/ask", json={"question": "What is Planck relation?", "document_id": doc_id})
        assert ask_res.status_code == 200
        ask_data = ask_res.json()
        assert "E = h * f" in ask_data["answer"]
        assert len(ask_data["sources"]) > 0
        assert ask_data["grounded"] is True


def test_upload_invalid_file_rejected(client):
    """Verify non-PDF uploads are rejected with 400 error."""
    files = {"file": ("notes.txt", b"plain text content", "text/plain")}
    res = client.post("/api/documents/upload", files=files)
    assert res.status_code == 400
    assert "PDF" in res.json()["detail"]


def test_document_not_found_returns_404(client):
    """Verify nonexistent document queries return 404."""
    res = client.get("/api/documents/nonexistent-uuid")
    assert res.status_code == 404
