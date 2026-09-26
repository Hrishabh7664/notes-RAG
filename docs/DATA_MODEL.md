# Context Studio — Data Model Specification

## Overview

Context Studio utilizes PostgreSQL with the `pgvector` extension (with SQLite fallback for lightweight development). All primary keys are UUIDs, and all entities maintain `created_at` and `updated_at` timestamps.

---

## Entity Relationship Overview

```mermaid
erDiagram
    users ||--o{ projects : owns
    projects ||--o{ conversations : contains
    projects ||--o{ documents : contains
    projects ||--o{ decisions : tracks
    projects ||--o{ tasks : manages
    projects ||--o{ facts : stores
    projects ||--o{ preferences : sets
    documents ||--o{ chunks : divides
    conversations ||--o{ messages : contains
    conversations ||--o{ context_snapshots : inspects
    messages ||--o| context_snapshots : references
    decisions ||--o| decisions : supersedes
```

---

## Tables & Schema

### `users`
Represents an authenticated user / workspace owner.
- `id`: UUID (Primary Key)
- `email`: VARCHAR(255) (Unique, Indexed)
- `hashed_password`: VARCHAR(255)
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE

### `projects`
Root aggregate entity. Every other context entity is scoped to a project.
- `id`: UUID (Primary Key)
- `user_id`: UUID (FK `users.id`, Indexed)
- `name`: VARCHAR(255)
- `description`: TEXT
- `status`: VARCHAR(50) (e.g. `active`, `archived`)
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE

### `conversations`
A chat thread scoped to a project with an assigned active model.
- `id`: UUID (Primary Key)
- `project_id`: UUID (FK `projects.id`, Indexed)
- `title`: VARCHAR(500)
- `active_model`: VARCHAR(100) (e.g. `ollama:qwen2.5:3b`, `openai:gpt-4o`)
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE

### `messages`
Individual turns in a conversation.
- `id`: UUID (Primary Key)
- `conversation_id`: UUID (FK `conversations.id`, Indexed)
- `role`: VARCHAR(20) (`user`, `assistant`, `system`)
- `content`: TEXT
- `model_id`: VARCHAR(100) (model that generated or processed this message)
- `token_count`: INTEGER
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE

### `documents`
Uploaded reference materials (PDFs, text files, notes).
- `id`: UUID (Primary Key)
- `project_id`: UUID (FK `projects.id`, Indexed)
- `title`: VARCHAR(500)
- `source_type`: VARCHAR(50) (`pdf`, `text`, `url`)
- `source_path`: VARCHAR(1000)
- `status`: VARCHAR(50) (`queued`, `processing`, `indexed`, `failed`)
- `progress`: INTEGER (0-100)
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE

### `chunks`
Extracted passages with embeddings for semantic retrieval.
- `id`: UUID (Primary Key)
- `document_id`: UUID (FK `documents.id`, Indexed)
- `page_start`: INTEGER
- `page_end`: INTEGER
- `section`: VARCHAR(500)
- `source_text`: TEXT
- `summary`: TEXT
- `embedding`: VECTOR(384) (HNSW indexed for cosine similarity)
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE

### `decisions`
Key architectural, technical, or business decisions recorded for the project.
- `id`: UUID (Primary Key)
- `project_id`: UUID (FK `projects.id`, Indexed)
- `decision`: TEXT
- `reason`: TEXT
- `decided_at`: TIMESTAMP WITH TIME ZONE
- `supersedes_id`: UUID (Self FK `decisions.id`, Nullable)
- `status`: VARCHAR(50) (`active`, `superseded`)
- `source_message_id`: UUID (FK `messages.id`, Nullable)
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE

### `tasks`
Tracked action items, bugs, or milestones.
- `id`: UUID (Primary Key)
- `project_id`: UUID (FK `projects.id`, Indexed)
- `title`: VARCHAR(500)
- `status`: VARCHAR(50) (`todo`, `in_progress`, `done`, `blocked`)
- `priority`: VARCHAR(20) (`low`, `medium`, `high`, `urgent`)
- `source_message_id`: UUID (FK `messages.id`, Nullable)
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE

### `facts`
Structured knowledge key-value pairs established during interactions.
- `id`: UUID (Primary Key)
- `project_id`: UUID (FK `projects.id`, Indexed)
- `key`: VARCHAR(255) (e.g. `primary_database`, `node_version`)
- `value`: TEXT
- `confidence`: FLOAT (0.0 - 1.0)
- `source_message_id`: UUID (FK `messages.id`, Nullable)
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE

### `preferences`
User conventions and coding style rules.
- `id`: UUID (Primary Key)
- `project_id`: UUID (FK `projects.id`, Indexed)
- `category`: VARCHAR(100) (e.g. `coding_style`, `testing_framework`)
- `value`: TEXT
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE

### `context_snapshots`
Powers the **Context Inspector** UI by recording the precise context package delivered to the LLM.
- `id`: UUID (Primary Key)
- `conversation_id`: UUID (FK `conversations.id`, Indexed)
- `message_id`: UUID (FK `messages.id`, Nullable)
- `model_id`: VARCHAR(100)
- `assembled_context`: JSONB (section-by-section breakdown)
- `token_count`: INTEGER
- `sources`: JSONB (list of source elements with weights and scores)
- `created_at`: TIMESTAMP WITH TIME ZONE
- `updated_at`: TIMESTAMP WITH TIME ZONE
