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
uv run ingest-pdf --file=../corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf --mode=DRY --skip=100 --show=10
uv run ingest-pdf --file=../corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf --mode=PROD
```

## PDF ingestion CLI

`ingest-pdf` (entry point `rag_service.ingest_cli:main`) reads a PDF with `pypdf`, splits it into token chunks with `tiktoken` (`cl100k_base`), and supports:

- `--file <path>` — PDF file to ingest (required).
- `--mode DRY|PROD` — `DRY` (default) prints selected chunks and never connects to Postgres/Ollama; `PROD` registers the file in `embedded_files` and stores chunks in `vector_store`.
- `--chunk-tokens <int>` (default `500`) and `--chunk-overlap <int>` (default `50`).
- `--skip <int>` (default `0`) and `--show <int>` (default `10`) — DRY mode only, select chunks after skipping.
- `--batch-size <int>` (default `32`) — PROD mode embedding batch size.
- `--model <name>` — overrides `OLLAMA_EMBEDDING_MODEL` for the `embedded_files.model_name` and embeddings.

`ingest_pdf_prod` is idempotent per `(content_sha256, model_name)`; re-running with the same content and model skips ingestion, while a new model re-chunks and stores a new `embedded_files` row.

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
- `0004_embedded_files_model_name` adds `model_name text NOT NULL` to `embedded_files`, drops the UNIQUE constraint on `file_name` and the old `content_sha256` index, and creates the UNIQUE index `embedded_files_content_sha256_model_name_uidx` on `(content_sha256, model_name)` so the same content can be re-embedded with a different model.
- Keep the `vector_store` schema aligned with `rag-service` (`src/main/resources/db/migration/`) and with `EMBEDDING_DIMENSIONS` (768 for `nomic-embed-text`).
- If you change embedding model dimensions, add a new migration, re-embed all documents, and update `EMBEDDING_DIMENSIONS`.

## Metadata conventions

- `src/rag_service/metadata.py` is the single source of truth for `vector_store.metadata`:
  - `ChunkMetadata(BaseModel)` with `ConfigDict(extra="forbid", frozen=True)`: `file_id: UUID` and `chunk_id: str` (non-empty) are required; `section_title`, `source_url`, `page` (`>= 0`) are optional and default to `None`.
  - `section_title` is populated from the PDF outline (bookmarks) via `chunking.extract_pdf` / `chunk_pages`: outline titles are matched to page text lines (whitespace-normalized, multiline headings supported), and each chunk gets the heading active at its first token. File-placeholder outline entries ending in `.pdf` are ignored; PDFs without an outline leave `section_title` as `None`. `source_url` is still not populated.
  - Unknown keys, missing required fields, and wrong types raise `pydantic.ValidationError` on construction / `ChunkMetadata.model_validate(...)`.
  - Stored JSON uses `doc.metadata.model_dump(mode="json", exclude_none=True)` (UUID becomes a string, `None` fields omitted); rows read back use `ChunkMetadata.model_validate(row["metadata"] or {})`.
- `Document.metadata` is typed as `ChunkMetadata`; `pgvector` metadata is a Pydantic object in Python and JSON in Postgres.
- Every chunk's `metadata["file_id"]` is the string form of the `embedded_files.id` it belongs to.
- `src/rag_service/embedded_files.py` has `EmbeddedFile` (including `model_name`), `compute_content_sha256(bytes)`, and `EmbeddedFilesRepository` (`find_by_file_name`, `find_by_content_sha256`, `find_by_content_sha256_and_model`, `register_if_absent`). `register_if_absent` is keyed on `(content_sha256, model_name)`; same content with a new model creates a new row, while an existing `(content_sha256, model_name)` returns `created=False`.
