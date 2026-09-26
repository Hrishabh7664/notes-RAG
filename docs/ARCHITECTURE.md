# Context Studio — Architecture Specification

## Overview

**Context Studio** is a persistent, model-agnostic context layer that sits between a user and multiple AI models. Instead of context being trapped inside one chat on one model, Context Studio stores project-scoped structured memory (facts, decisions, tasks, files, preferences, conversation history) and assembles a compact, ranked, model-specific context package on every request.

> **Core Value Proposition**: The model should be replaceable; the user's context should not be.

---

## Architectural Principles

1. **Project is the Root Entity**: All documents, conversations, decisions, tasks, files, and memories belong to a project.
2. **Model-Agnostic Interface**: Business logic never imports a specific provider SDK. All providers implement the unified `ModelAdapter` abstract base class.
3. **Context Inspector as a First-Class Feature**: Every single request captures and persists the exact context package sent to the model (token breakdown, source references, relevance/recency/importance scores).
4. **Decision Memory**: Past architectural decisions (e.g. choice of database, libraries, patterns) are preserved and surfaced when related topics recur to prevent architectural regressions.
5. **Local-First, Cloud-Optional**: Local models via Ollama work with zero configuration or keys. Cloud providers (OpenAI, Anthropic, Gemini) are opt-in via environment variables.
6. **Structured Memory Over Raw History**: Prompts do not contain unbounded conversation dumps; rather, conversation turns are extracted, ranked, compressed, and structured into dedicated prompt slots.

---

## High-Level Architecture Diagram

```mermaid
flowchart TD
    User([User / Web UI]) <-->|Chat & Inspection| API[FastAPI Application]

    subgraph Context Engine
        API --> Intent[1. Intent Classification]
        Intent --> Retrieval[2. Multi-Source Retrieval]
        Retrieval --> Ranking[3. Scoring & Deduplication]
        Ranking --> Budgeting[4. Token Budgeting & Compression]
        Budgeting --> Assembler[5. Context Assembler]
        Assembler --> Inspector[6. Context Snapshot Persistence]
    end

    subgraph Memory & Ingestion Layer
        Retrieval <--> VectorStore[(pgvector / SentenceTransformers)]
        Retrieval <--> RelationalDB[(PostgreSQL / SQLite)]
        API --> Ingestion[PDF / Text Ingestion Pipeline]
        Ingestion --> VectorStore
        API --> Extractor[Post-Chat Memory Extractor]
        Extractor --> RelationalDB
    end

    subgraph Model Adapter Layer
        Assembler --> Router[Adapter Router]
        Router -->|Local| Ollama[Ollama Adapter]
        Router -->|Cloud| OpenAI[OpenAI Adapter]
        Router -->|Cloud| Anthropic[Anthropic Adapter]
        Router -->|Cloud| Gemini[Gemini Adapter]
    end

    Ollama --> Response[Response Stream / Text]
    OpenAI --> Response
    Anthropic --> Response
    Gemini --> Response
    Response --> Inspector
    Response --> Extractor
    Response --> User
```

---

## Context Assembly Pipeline

Every user prompt undergoes an automated multi-step pipeline:

1. **Intent Classification**: Evaluates the incoming prompt to identify thematic intent and generate semantic query vectors.
2. **Multi-Source Retrieval**: Queries in parallel across:
   - **Semantic Search**: Top-K document chunks matching vector similarity.
   - **Structured Memory**: Active decisions, pending tasks, project facts, and user preferences.
   - **Episodic Timeline**: Chronological project milestone events.
   - **Recency**: The last $N$ turns of the active conversation.
3. **Scoring & Ranking**: Computes combined relevance for each candidate:
   $$\text{Score} = \text{Relevance} \times \text{Recency} \times \text{Importance} \times \text{SourceWeight}$$
4. **Token Budgeting**: Respects the active model's context window, reserves 25% for generation, drops low-ranked entries, and compresses large blocks when necessary.
5. **Assembly**: Emits a structured system prompt partitioned into distinct labeled blocks:
   - `[PROJECT]`
   - `[STACK]`
   - `[DECISIONS]`
   - `[CURRENT TASK]`
   - `[RELEVANT FILES]`
   - `[RELEVANT MEMORY]`
   - `[RECENT EXCHANGE]`
   - `[USER REQUEST]`
6. **Snapshot**: Writes a permanent record to `context_snapshots` including per-source scores for review in the Context Inspector UI.
7. **Post-Processing Memory Extraction**: Inspects the assistant's response to extract and update structured facts, tasks, and decisions (superseding prior decisions when conflicts arise).
