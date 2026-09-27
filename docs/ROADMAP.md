# Lumen Study — Product & Technical Roadmap

This roadmap outlines planned modules and architectural enhancements following the core MVP release.

---

## Phase 1: Ingestion Extensions (Near-Term)

### 1. YouTube Video & Lecture Ingestion
- **Transcript Fetching**: Ingest public video transcripts and timed subtitles via `yt-dlp` or YouTube Data APIs.
- **Timestamp Chunking**: Chunk subtitles by natural speech pauses while preserving timestamp spans (e.g. `[12:30 - 15:45]`).
- **Visual Frame Capture**: Extract keyframe images on slide transitions to include diagrams directly in generated study notes.
- **Timestamp Citations**: Interactive UI links that open the video at the exact cited timestamp.

### 2. Optical Character Recognition (OCR) for Scanned PDFs
- **Scanned Document Detection**: Detect when PyMuPDF extracts zero selectable text.
- **Local OCR Engine**: Integrate offline OCR (Tesseract / Surya OCR) to extract text and layout coordinates from scanned pages.
- **Table & Equation Recognition**: Parse LaTeX formulas and tables from document scans.

---

## Phase 2: Active Recall & Learning Tools

### 1. Anki-Compatible Flashcard Generation
- Automatically synthesize spaced-repetition flashcards from extracted definitions and formulas.
- Export directly to `.apkg` (Anki deck format) or CSV.

### 2. Practice Exam & MCQ Generator
- Generate multiple-choice questions (MCQs), short-answer questions, and answer keys tied to chunk page references.
- Interactive quiz mode within the UI.

---

## Phase 3: Advanced Knowledge Synthesis

### 1. Multi-Document Cross-Referencing
- Compare perspectives across multiple textbooks or course notes.
- Automated synthesis of course-wide study guides with consolidated terminology indices.

### 2. Interactive Mind Maps & Concept Graphs
- Generate Mermaid diagrams or interactive graph visualizations showing relationships between core concepts.

---

## Phase 4: Desktop Packaging & Native Distribution

### 1. Electron / Tauri Desktop Bundle
- Package frontend and Python backend into a single double-clickable desktop application for Windows, macOS, and Linux.
- Embedded local database and automatic Ollama lifecycle management.
