# Context Studio — Product Roadmap

## Vision
To establish a universal, model-agnostic context layer that empowers developers and knowledge workers to switch AI models on demand without losing their project history, architectural decisions, and structured domain memories.

---

## 8-Phase Core Delivery Plan

- [x] **Phase 0 — Bootstrap**
  - Monorepo layout, MIT license, `.gitignore`, `.env.example`, `docker-compose.yml`, `Makefile`, and initial documentation.
- [ ] **Phase 1 — Backend Skeleton**
  - FastAPI asynchronous framework, configuration management, async database sessions, Alembic setup, and health check routes.
- [ ] **Phase 2 — Data Model & Storage**
  - Complete schema implementation for Users, Projects, Conversations, Messages, Documents, Chunks, Decisions, Tasks, Facts, Preferences, and Context Snapshots. Alembic migrations and database seeding script.
- [ ] **Phase 3 — Unified Model Adapters**
  - Abstract base adapter `ModelAdapter` with token counting, completion, and streaming. Implementations for Ollama (local default), OpenAI, Anthropic, and Gemini behind an adapter router.
- [ ] **Phase 4 — Ingestion & Embeddings**
  - PDF parser (PyMuPDF) with page-aware chunking, plain text parser, conversation ingestion, local sentence-transformer vector embedding, and background job worker.
- [ ] **Phase 5 — Context Engine**
  - Multi-source parallel retrieval, relevance/recency/importance ranking, model context window budgeting, prompt assembler, snapshot generator, and post-chat memory extraction. Golden-file assembly test.
- [ ] **Phase 6 — Chat API & Streaming**
  - End-to-end chat orchestration endpoint with Server-Sent Events (SSE) streaming and Context Inspector snapshot retrieval.
- [ ] **Phase 7 — Frontend Application**
  - Modern React 18 + TypeScript + Vite + Tailwind CSS dashboard. Interactive Workspace featuring Project Switcher, File Tree, Memory Panel, Decision Timeline, Conversation Pane, Model Selector, and the flagship **Context Inspector**.
- [ ] **Phase 8 — Polish & Integration**
  - Comprehensive documentation, Mermaid architecture diagram, automated `make demo` target, test suite verification, and deployment readiness.

---

## Post-MVP Roadmap (Future Horizons)

1. **Git Integration & Codebase Awareness**:
   - Automated git repository tracking with branch-aware context switching and commit diff ingestion.
2. **Context Graph Visualization**:
   - Interactive visual graph rendering relationships between decisions, tasks, facts, and source documents.
3. **Local File Watchers**:
   - Background file-system monitors that incrementally update project chunks as files change on disk.
4. **Context Bundle Export / Import**:
   - Portable `.context` archive packages for frictionless sharing of curated project context across teams.
5. **Zero-Knowledge Encryption at Rest**:
   - Client-side or field-level AES-GCM encryption for enterprise and high-sensitivity project context.
6. **Hybrid Local/Cloud Context Guard**:
   - Automated privacy filter ensuring sensitive proprietary documents remain in local Ollama context while routing generalized logic to cloud models.
