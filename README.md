# Local Study Material Generator

A privacy-first desktop-ready study assistant for turning books/PDFs into structured study notes and professionally formatted PDFs. The core workflow is local: FastAPI, PostgreSQL/pgvector, Sentence Transformers, Ollama, PyMuPDF, and ReportLab. Internet is only needed for future YouTube ingestion.

## MVP status

The current MVP supports:

- PDF upload with page-aware extraction and incremental chunking
- chapter/section-aware hierarchical summarization through Ollama
- local embeddings and grounded RAG question answering
- generated study-book PDFs with cover, contents, headings, callouts, source references, and page numbers
- resumable background jobs, cached intermediate summaries, and progress reporting
- a React UI shell organized around Books, YouTube, Generated Notes, Study Library, and Ask AI

YouTube ingestion, visual frame selection, flashcards, MCQs, browser extension, and packaged Electron/Tauri delivery are intentionally isolated as the next modules; the API already has a source abstraction so they can be added without changing the summarizer or renderer.

## Quick start

### 1. Local services

```bash
docker compose up -d db
python -m venv .venv
# Windows: .venv\\Scripts\\activate
pip install -r backend/requirements.txt
copy .env.example .env
```

Install [Ollama](https://ollama.com), then pull a small model:

```bash
ollama pull qwen2.5:3b
```

For CPU-only machines, use a quantized 3B model. For 16 GB RAM or a modest GPU, a 7B/8B quantized model usually gives better notes. The embedding model downloads once and then runs locally; set `EMBEDDING_MODEL` to a locally cached Sentence Transformer if the machine must be fully offline from first launch.

### 2. Start the API

```bash
uvicorn app.main:app --app-dir backend --reload
```

Open `http://localhost:8000/docs` for the API or start the frontend:

```bash
cd frontend
npm install
npm run dev
```

The frontend expects the API at `http://localhost:8000`.

### 3. Generate notes

Upload a PDF from the Books screen. The API returns a job id. Poll `/api/jobs/{id}` until it is complete, then download `/api/documents/{document_id}/notes.pdf`. Ask questions through `/api/ask` with the document id or across the whole local library.

## Configuration

Copy `.env.example` to `.env`. Important settings:

- `DATABASE_URL`: PostgreSQL URL; pgvector is enabled by the Docker image.
- `OLLAMA_BASE_URL` / `OLLAMA_MODEL`: local LLM endpoint and selected model.
- `EMBEDDING_MODEL`: Sentence Transformers model name or local path.
- `CHUNK_SIZE` and `CHUNK_OVERLAP`: resource-conscious chunking controls.
- `STORAGE_DIR`: local-only location for uploads, caches, and generated PDFs.

For a zero-service development fallback, set `DATABASE_URL=sqlite:///./study_materials.db`; vector search then uses cosine similarity in Python. PostgreSQL + pgvector is recommended for the intended multi-document library.

## Architecture

```text
PDF / future YouTube source
        |
 ingestion -> pages -> sections -> chunks -> chunk summaries
                                      |             |
                                  embeddings    cached summaries
                                      |             v
                              local vector RAG -> final study book PDF
```

The backend is split into ingestion, chunking, LLM, embeddings, retrieval, rendering, and jobs modules. AI-generated content is stored separately from source text and every answer includes page references when available.

## Privacy and limitations

No document or prompt is sent to a cloud AI provider. Ollama and Sentence Transformers run on the desktop. YouTube support will necessarily fetch public transcript/video data when implemented. PDF extraction is text-first in this MVP; scanned PDFs need OCR and diagram extraction is a planned extension. Large jobs are processed page/chunk by page/chunk and persist after each stage so a restart can resume.

## Tests

```bash
pytest -q
```
