# AGENTS.md — rag-service-python

## Stack

- Python 3.13 managed by `uv` (`.python-version`; `pyproject.toml` + `uv.lock`)
- FastAPI + uvicorn, Pydantic settings
- Explicit `psycopg` 3 + `pgvector` SQL (no ORM, no AI framework) for vector storage and cosine similarity search
- Direct Ollama HTTP calls via `httpx` (`POST /api/embed`, model `nomic-embed-text`, 768 dimensions)
- Alembic migrations under `alembic/versions/`; schema mirrors `rag-service` (Flyway)
- Testing: pytest + Testcontainers (`pgvector/pgvector:pg19`)
- Shared infrastructure: `../docker-compose.yml` (Postgres on host port `5433`, Ollama on `11434` with `ollama-pull` pulling `nomic-embed-text`)
- Run locally: `../run-rag-service-python.sh` (FastAPI on port `8000`)

## Commands

```bash
uv sync                                  # install dependencies into .venv, update uv.lock
uv run pytest tests/unit                 # unit tests only, no Docker
uv run pytest                            # unit + integration tests (Docker required)
uv run alembic upgrade head              # apply migrations to DB_URL (default local Postgres from compose)
uv run uvicorn rag_service.main:app --port 8000
```

## Testing rules

- **After any code change, run the unit tests:**
  ```bash
  uv run pytest tests/unit
  ```
  Unit tests live in `tests/unit/`, must be fast, and must not need Docker, Postgres, or Ollama.
- **When a big piece of work is done, also run all integration tests:**
  ```bash
  uv run pytest
  ```
  This runs unit tests and integration tests in `tests/integration/`. Docker must be running.
  A "big piece of work" means a completed feature, refactor, dependency change, or schema/migration change.
- Do not report work as done if the required test run has not passed.

## Integration test conventions

- Integration tests live in `tests/integration/` and are named `test_*_integration.py`.
- Shared Docker/Testcontainers/DB/Alembic setup lives **only** in `tests/integration/conftest.py`:
  - `postgres_container` — one session-scoped `pgvector/pgvector:pg19` Testcontainer.
  - `database_url` — connection URL + runs `alembic upgrade head` once
  - `embedding_client` — stub by default; real `OllamaEmbeddingClient` when `TEST_OLLAMA=true`.
  - `vector_store`, `api_client`.
- Individual test files must **not** create, start, stop, or otherwise manage Docker containers or run Alembic themselves. Request fixtures instead.
- By default tests use `DeterministicEmbeddingClient` (768-dim hashed bag-of-words), so no Ollama is needed. To test against the Compose Ollama with real `nomic-embed-text`:
  ```bash
  docker compose up -d
  cd rag-service-python && TEST_OLLAMA=true uv run pytest
  ```
  (`OLLAMA_BASE_URL` defaults to `http://localhost:11434`.) Tests must work in both modes.

## Schema migrations

- All schema changes go in Alembic revisions under `alembic/versions/`.
- Existing revisions are immutable; add a new revision (e.g. `0003_...`) instead of editing an applied one.
- `0001_enable_pgvector` runs `CREATE EXTENSION IF NOT EXISTS vector`.
- `0002_create_vector_store` creates `public.vector_store` (`id uuid PRIMARY KEY`, `content text`, `metadata json`, `embedding vector(768)`) and HNSW cosine index `spring_ai_vector_index`.
- `0003_create_embedded_files` creates `public.embedded_files` (`id uuid PRIMARY KEY`, `file_name text NOT NULL UNIQUE`, `content_sha256 text NOT NULL` with lowercase 64-hex check, `stored_at timestamptz NOT NULL DEFAULT now()`) plus an index on `content_sha256`. This table is Python-service ingestion bookkeeping; `rag-service` (Java) does not have it.
- Keep the `vector_store` schema aligned with `rag-service` (`src/main/resources/db/migration/`) and with `EMBEDDING_DIMENSIONS` (768 for `nomic-embed-text`).
- If you change embedding model dimensions, add a new migration, re-embed all documents, and update `EMBEDDING_DIMENSIONS`.

## Metadata conventions

- `src/rag_service/metadata.py` is the single source of truth for `vector_store.metadata`:
  - `ChunkMetadata(BaseModel)` with `ConfigDict(extra="forbid", frozen=True)`: `file_id: UUID` and `chunk_id: str` (non-empty) are required; `section_title`, `source_url`, `page` (`>= 0`) are optional and default to `None`.
  - Unknown keys, missing required fields, and wrong types raise `pydantic.ValidationError` on construction / `ChunkMetadata.model_validate(...)`.
  - Stored JSON uses `doc.metadata.model_dump(mode="json", exclude_none=True)` (UUID becomes a string, `None` fields omitted); rows read back use `ChunkMetadata.model_validate(row["metadata"] or {})`.
- `Document.metadata` is typed as `ChunkMetadata`; `pgvector` metadata is a Pydantic object in Python and JSON in Postgres.
- Every chunk's `metadata["file_id"]` is the string form of the `embedded_files.id` it belongs to.
- `src/rag_service/embedded_files.py` has `EmbeddedFile`, `compute_content_sha256(bytes)`, and `EmbeddedFilesRepository` (`find_by_file_name`, `find_by_content_sha256`, `register_if_absent`). Use `register_if_absent` to check whether a file was already embedded and to get its id; compare `content_sha256` to detect changed file content under the same file name.
