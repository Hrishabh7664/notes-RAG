# Lumen Study (Local Study Material Generator)

A privacy-first, desktop-ready study assistant and RAG engine that turns textbooks and lecture PDFs into structured study notes and professionally styled 2-column A4 booklets.

All processing runs **100% locally on your machine**:
- **FastAPI** web framework with Pydantic v2 schemas and background jobs
- **Ollama** (`qwen2.5:3b`) for structured academic summarization
- **Ollama** (`all-minilm`) for local 384-dimensional vector embeddings
- Switch between installed text-generation models in the app; the selected model is saved locally
- **PyMuPDF** (`pymupdf`) for page-aware extraction
- **ReportLab** for professional 2-column A4 booklet compilation
- **yt-dlp** for caption-only YouTube lecture ingestion, with local timestamped summaries
- **React + TypeScript + Vite** modern web user interface

Generated study-note text is capped at one quarter of the source word count. YouTube caption processing requires a supported JavaScript runtime for yt-dlp, such as Node.js 22+ or Deno 2.3+.

No document contents, prompts, or embeddings are ever sent to cloud AI providers.

---

## Architecture

```mermaid
flowchart TD
    User([User / Browser UI]) -->|Upload PDF| API[FastAPI Backend: backend/app/main.py]
    API -->|Enqueue Task| Jobs[Background Job Worker: backend/app/jobs.py]

    subgraph Pipeline [Four-Stage Processing Pipeline]
        Jobs -->|Stage 1: 5%| Ingest[PDF Ingestion: backend/app/services/pdf_ingest.py]
        Ingest -->|Sliding Window| Chunks[Page-Aware Chunks]
        
        Chunks -->|Stage 2: 5-85%| Ollama[Local LLM Notes: backend/app/services/ollama.py]
        
        Chunks -->|Stage 3: 90%| Embed[Vector Indexing: backend/app/services/embeddings.py]
        
        Ollama -->|Stage 4: 100%| Render[ReportLab Booklet: backend/app/services/render_pdf.py]
    end

    Jobs -->|Persist Data| DB[(Database: SQLite / PostgreSQL)]
    Render -->|Output PDF| Storage[data/output/document-{id}.pdf]

    User -->|Ask Question| API
    API -->|Vector Similarity| RAG[Grounded RAG Engine: backend/app/services/rag.py]
    RAG <--> DB
    RAG -->|Strict Grounding Prompt| Ollama
    Ollama -->|Page-Grounded Citations| User
```

---

## Quick Start

### 1. Prerequisites
- Python 3.11+
- Node.js 18+
- [Ollama](https://ollama.com) installed locally

Pull the default study model:
```bash
ollama pull qwen2.5:3b
```

### 2. Backend Setup
```bash
# Clone and enter repo
git clone https://github.com/Hrishabh7664/notes-RAG.git
cd notes-RAG

# Create virtual environment
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate

pip install -r backend/requirements.txt
copy .env.example .env   # On Linux/macOS: cp .env.example .env
```

### 3. Run Development Servers

**Using Makefile:**
```bash
# Run tests
make test

# Start backend (http://localhost:8000)
make dev-backend

# Start frontend (http://localhost:5173)
make dev-frontend
```

**Or manually:**

Terminal 1 (Backend):
```bash
uvicorn app.main:app --app-dir backend --reload --port 8000
```

Terminal 2 (Frontend):
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` to access the Lumen Study web application. Interactive API docs are available at `http://localhost:8000/docs`.

---

## Configuration Settings

Settings are managed in [backend/app/config.py](file:///c:/Users/hrishabh/githubmy/RAG/backend/app/config.py) and can be customized via `.env`:

| Setting | Default Value | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./study_materials.db` | Database connection string (SQLite or PostgreSQL) |
| `OLLAMA_HOST` | `http://localhost:11434` | Local Ollama API daemon URL |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Local LLM model for academic summarization |
| `EMBEDDING_MODEL` | `all-minilm` | Local Ollama embedding model; pull it with `ollama pull all-minilm` |
| `CHUNK_SIZE` | `1800` | Target sliding window character size |
| `CHUNK_OVERLAP` | `250` | Overlap character length across chunks |
| `RAG_TOP_K` | `6` | Number of chunks retrieved during Q&A |
| `DATA_DIR` | `./data` | Directory for uploads, cache, and generated PDFs |
| `OUTPUT_DIR` | `./data/output` | Destination path for generated PDF booklets |
| `MAX_WORKERS` | `2` | Worker pool threads for background tasks |

---

## Offline-Safe Graceful Degradation

Lumen Study is engineered to operate seamlessly even when local AI dependencies are unavailable:
1. **Ollama Offline**: If the local Ollama daemon is offline or uninstalled, ingestion does not crash. The pipeline falls back to using raw source text excerpts, builds the study booklet PDF, and marks the job `complete` with a degraded warning.
2. **Embeddings Unavailable**: If vector embedding fails, the study booklet is still generated and downloadable, while semantic search is cleanly disabled.
3. **Crash Recovery**: If the server process restarts mid-job, interrupted jobs left in `processing` state are automatically detected and marked `failed` on reboot (`interrupted by restart`).

---

## Running Automated Tests

```bash
# Run all unit and integration tests
PYTHONPATH=backend pytest -v backend/tests -o cache_dir=.pytest_cache_local
```

Test coverage includes:
- `test_chunking.py`: Page-boundary preservation, overlap correctness, and heuristic section detection.
- `test_rag.py`: Cosine ranking, grounding prompt construction, and citation parsing.
- `test_ollama.py`: JSON parsing fallbacks, timeout retries with backoff, and availability checks.
- `test_endpoints.py`: Upload $\rightarrow$ job execution $\rightarrow$ notes.pdf generation and `/api/ask` grounded Q&A.

---

## License

MIT License. See [LICENSE](file:///c:/Users/hrishabh/githubmy/RAG/LICENSE) for details.
