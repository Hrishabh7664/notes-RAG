# Context Studio

**Context Studio** is a persistent, model-agnostic context layer that sits between you and any AI model, ensuring your project memory, architectural decisions, tasks, and reference documents never get trapped inside a single chat window or proprietary ecosystem. Whenever you prompt, Context Studio retrieves relevant knowledge from structured memory and semantic search, ranks and budgets it against your chosen model's context window, and exposes the exact assembled context package via a real-time **Context Inspector**—allowing you to switch seamlessly between local Ollama models and cloud providers like OpenAI, Anthropic, or Gemini mid-project with zero context loss.

---

## Quickstart in 3 Commands

```bash
# 1. Start Postgres (with pgvector) and Redis
docker compose up -d

# 2. Setup environment and install dependencies
cp .env.example .env && make migrate && make seed

# 3. Start development servers (Backend: http://localhost:8000, Frontend: http://localhost:5173)
make dev
```

---

## Architectural Principles

- **Project is the Root Entity**: All documents, decisions, tasks, conversations, and facts belong to a project.
- **Model-Agnostic Interface**: Business logic never imports vendor SDKs directly; all models conform to `ModelAdapter`.
- **Context Inspector as Flagship Feature**: Inspect the exact token counts, source chunks, and ranking scores for every prompt.
- **Decision Memory**: Retain and surface critical design decisions to prevent architectural regressions across model switches.
- **Local-First, Cloud-Optional**: Instant local workflow with Ollama (`qwen2.5:3b`); cloud models (GPT-4o, Claude 3.5 Sonnet, Gemini 2.5) are opt-in.

---

## Monorepo Layout

```
context-studio/
├── docs/                 # Architecture, Data Model, and Roadmap
├── backend/              # FastAPI, SQLAlchemy 2.x async, pgvector, adapters, context engine
│   ├── app/
│   │   ├── adapters/     # Unified model adapters (Ollama, OpenAI, Anthropic, Gemini)
│   │   ├── api/          # REST & SSE endpoints
│   │   ├── context/      # Retrieval, ranking, budgeting, assembler, inspector
│   │   ├── ingest/       # PDF (PyMuPDF) and text ingestion
│   │   ├── memory/       # Semantic, structured, and episodic memory
│   │   └── models/       # SQLAlchemy async entities
│   └── tests/            # Pytest test suite with golden-file fixtures
└── frontend/             # React 18, TypeScript, Vite, Tailwind CSS
    └── src/
        ├── components/   # ContextInspector, ConversationPane, ModelSelector, MemoryPanel
        └── pages/        # Workspace, Projects, Settings
```

---

## Documentation

- [Architecture Guide](docs/ARCHITECTURE.md)
- [Data Model & Schema](docs/DATA_MODEL.md)
- [Roadmap & Changelog](docs/ROADMAP.md)

---

## License

MIT © Context Studio Contributors
