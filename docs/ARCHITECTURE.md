# Lumen Study — Architecture & Pipeline Specification

## System Overview

**Lumen Study** is an offline, privacy-first desktop study assistant and RAG (Retrieval-Augmented Generation) pipeline. It takes textbooks, lecture notes, and academic PDFs and converts them into structured study notes, professionally styled 2-column A4 PDF booklets, and interactive, grounded Q&A with verifiable page citations.

> **Privacy Guarantee**: All processing (extraction, summarization, embedding, retrieval, rendering) occurs 100% on the local machine without sending document contents or prompts to any cloud API.

---

## Architectural Pipeline Diagram

```mermaid
flowchart TD
    User([User / Browser UI]) -->|1. Upload PDF| API[FastAPI Web Server<br/>backend/app/main.py]
    API -->|Enqueue Task| Jobs[Background Job Worker<br/>backend/app/jobs.py]

    subgraph Pipeline [Four-Stage Processing Pipeline]
        Jobs -->|Stage 1: 5%| Ingest[PDF Ingestion & Page Extraction<br/>backend/app/services/pdf_ingest.py]
        Ingest -->|Sliding Window Chunks| Chunker[Page-Aware Chunker]
        
        Chunker -->|Stage 2: 5-85%| Ollama[Local LLM Structured Summarizer<br/>backend/app/services/ollama.py<br/>Model: qwen2.5:3b]
        
        Chunker -->|Stage 3: 90%| Embed[Sentence Transformers<br/>backend/app/services/embeddings.py<br/>Model: all-MiniLM-L6-v2]
        
        Ollama -->|Stage 4: 100%| Render[ReportLab 2-Column Booklet Renderer<br/>backend/app/services/render_pdf.py]
    end

    Jobs -->|Save Document, Chunks, Job| DB[(Database: SQLite / PostgreSQL)]
    Render -->|Write File| PDF[data/output/document-{id}.pdf]

    User -->|2. Ask Grounded Question| API
    API -->|Query Vector + Dot Product| RAG[Grounded RAG Engine<br/>backend/app/services/rag.py]
    RAG <--> DB
    RAG -->|Strict Grounding Prompt| Ollama
    Ollama -->|Page-Cited Response| User
```

---

## Pipeline Stages & File Reference

### 1. Ingestion & Page-Aware Chunking (`backend/app/services/pdf_ingest.py`)
- **Extraction**: Uses PyMuPDF (`fitz`) to extract text page-by-page, preserving 1-indexed page boundaries in `Page(number, text)`.
- **Chunking**: Applies sliding window (`chunk_size=1800`, `chunk_overlap=250`). Never merges text from non-adjacent pages. Every chunk records `page_start` and `page_end`.
- **Section Extraction**: Heuristically detects the first non-empty line of the chunk that is < 80 characters and begins with a capital letter or numbering pattern (`1.`, `1.1`, `Chapter`, `Section`). Falls back to `"Untitled Section"`.

### 2. Structured Hierarchical Summarization (`backend/app/services/ollama.py`)
- **Inference**: Connects to locally running Ollama via `POST /api/generate` with timeout of 120s and up to 2 retries on connection error.
- **Output Schema**: Instructs LLM to return strict JSON containing:
  - `summary`: Concise synthesis paragraph
  - `definitions`: Key terminology definitions
  - `formulas`: Equations and mathematical laws
  - `terminology`: Important concepts and terms
  - `examples`: Worked illustrations
  - `exam_tips`: High-yield reminders or common pitfalls
- **Graceful Fallback**: If JSON parsing fails, the raw LLM output is preserved as `summary`. If Ollama is offline, the pipeline uses source text excerpts, marks the job `complete` with a warning, and continues.

### 3. Local Embeddings & Vector Indexing (`backend/app/services/embeddings.py`)
- **Model**: `sentence-transformers/all-MiniLM-L6-v2` generating 384-dimensional normalized vectors.
- **Lazy Loading**: Loaded only on first embedding call to maintain sub-second server startup.
- **Storage**: Vectors stored as JSON arrays in `embedding_json` (SQLite) or native `vector(384)` (pgvector).
- **Similarity**: Since vectors are normalized, cosine similarity is calculated via high-speed NumPy dot product.

### 4. Professional Study Booklet PDF (`backend/app/services/render_pdf.py`)
- **Layout**: ReportLab A4 2-column format using `BaseDocTemplate`, `Frame`, and `PageTemplate`.
- **Cover Page**: Document title, source filename, page count, chunk count, generation timestamp, privacy declaration.
- **Table of Contents**: Formats section headings with starting page numbers.
- **Content Blocks**: 14pt bold section headers, blue page spans (`Pages X–Y`), summary paragraph, labeled sub-blocks.
- **Callout Boxes**: Cornsilk background (`#FFF8DC`) with thin golden borders (`#D4AF37`) for exam tips and critical warnings.
- **Running Headers & Footers**: Header shows title and page numbers; footer displays timestamp and privacy badge.

### 5. Grounded RAG Q&A (`backend/app/services/rag.py`)
- **Retrieval**: Vector cosine similarity ranking over document chunks (or library-wide).
- **Grounding Prompt**: Strict academic assistant prompt enforcing:
  > *"Answer using ONLY the CONTEXT below. If the answer is not supported by the context, respond exactly: 'The provided material does not cover this.' Always cite page ranges like [Pages 2-3]."*
- **Citation Parsing**: Regex parsing of citations to drive clickable UI chips that link directly to source pages.

### 6. Background Jobs & Recovery (`backend/app/jobs.py`)
- **Executor**: Python `ThreadPoolExecutor(max_workers=2)` manages background execution.
- **Progress Tracking**: 5% (Extraction) $\rightarrow$ 5–85% (Summarization) $\rightarrow$ 90% (Embedding) $\rightarrow$ 100% (Render).
- **Restart Recovery**: `mark_interrupted_jobs_failed()` checks on startup for jobs left in `processing` and marks them `failed` with `"interrupted by restart"`.
