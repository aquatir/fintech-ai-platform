# AGENTS.md — rag-service-python

## Stack

- Python 3.13 managed by `uv` (`.python-version`; `pyproject.toml` + `uv.lock`)
- FastAPI + uvicorn, Pydantic settings
- Explicit `psycopg` 3 + `pgvector` SQL (no ORM, no AI framework) for vector storage and cosine similarity search
- Direct Ollama HTTP calls via `httpx` to host Ollama (`POST /api/embed` with `nomic-embed-text`, 768 dimensions; `POST /api/chat` with `qwen3:0.6b` by default, passing `options` `num_ctx=4096`, `num_predict=512`, `temperature=0.0`)
- OpenTelemetry tracing exported to self-hosted Langfuse (`opentelemetry-api`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`, `opentelemetry-instrumentation-fastapi`); disabled unless `LANGFUSE_ENABLED=true`
- Alembic migrations under `alembic/versions/`; schema mirrors `rag-service` (Flyway)
- Testing: pytest + Testcontainers (`pgvector/pgvector:pg19`)
- Shared infrastructure: `../docker-compose.yml` (Postgres on host port `5433`, self-hosted Langfuse on host port `3000` with `langfuse-worker`, ClickHouse, Redis, MinIO, Langfuse Postgres). Ollama runs natively on the host at `http://localhost:11434` (not in Docker); required models `nomic-embed-text` and `qwen3:0.6b` (pull with `ollama pull ...` or `../pull-ollama-models.sh`)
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
- `--mode DRY|PROD|DELETE` — `DRY` (default) prints selected chunks and never connects to Postgres/Ollama; `PROD` registers the file in `embedded_files` and stores chunks in `vector_store`; `DELETE` removes the file's `embedded_files` row(s) and matching `vector_store` chunks for the selected model (or `--model`) without parsing the PDF, printing deleted counts.
- `--chunk-tokens <int>` (default `500`) and `--chunk-overlap <int>` (default `50`).
- `--skip <int>` (default `0`) and `--show <int>` (default `10`) — DRY mode only, select chunks after skipping.
- `--batch-size <int>` (default `8`) — PROD mode embedding batch size. On CPU-only Ollama, 32-chunk batches can exceed the HTTP read timeout; `OLLAMA_EMBEDDING_TIMEOUT` (default `300` seconds) controls the embedding client timeout. If a batch fails, partially stored chunks and the `embedded_files` row are cleaned up automatically.
- `--progress-interval <seconds>` (default `10`) — PROD mode progress output interval; prints `done/total`, remaining chunks, elapsed, speed (chunks/s), and ETA to stdout with flush after each batch (throttled to the interval, plus initial and final lines).
- `--model <name>` — overrides `OLLAMA_EMBEDDING_MODEL` for the `embedded_files.model_name` and embeddings.

`ingest_pdf_prod` is idempotent per `(content_sha256, model_name)`; re-running with the same content and model skips ingestion, while a new model re-chunks and stores a new `embedded_files` row.

## Q&A endpoint (`POST /ask`)

`POST /ask` accepts `{"question": "...", "top_k": 5}` (`top_k` optional, `1..20`, default from `DEFAULT_TOP_K` / `Settings.default_top_k = 5`), retrieves top-K chunks from `vector_store` using `Retriever.similarity_search` (`PgVectorStore`), and calls Ollama `/api/chat` with `OLLAMA_CHAT_MODEL` (default `qwen3:0.6b`). The response is `{"answer": str, "citations": [{chunk_id, file_id, page, section_title, similarity, excerpt}], "model": str}`; the prompt requires inline `[chunk_id]` citations and refuses when retrieved context is empty (in which case the chat model is not called).

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "What is the target maximum execution time for an SCT Inst Transaction?", "top_k": 5}' | jq .
```

`src/rag_service/chat.py` holds the `ChatClient` protocol, `ChatResult` (`content`, optional `input_tokens`/`output_tokens`), and `OllamaChatClient`; `src/rag_service/vector_store.py` holds `Document`, the `Retriever` protocol, and `PgVectorStore`; `src/rag_service/qa.py` holds `AskRequest`, `AskResponse`, `Citation`, `build_messages`, and pure `QaService` (no tracing imports); `src/rag_service/tracing.py` configures OpenTelemetry/Langfuse export, `json_attr`, and the protocol-preserving tracing wrappers (`TracedEmbeddingClient`, `TracedChatClient`, `TracedVectorStore`, `TracedQaService`). `main.py` builds the app via `create_app()` (configuring tracing before middleware is built), creates raw clients in the FastAPI `lifespan`, and wraps them as `TracedEmbeddingClient` -> `PgVectorStore` -> `TracedVectorStore`, `TracedChatClient`, and `TracedQaService(QaService(...))`; `get_qa_service` is a dependency so tests override it with deterministic fakes. `GET /health` returns `{"status": "ok"}`. Ollama failures in `POST /ask` map to HTTP errors: timeout -> `504`, Ollama non-2xx -> `502`, unreachable -> `503`. Timeouts are configurable via `OLLAMA_EMBEDDING_TIMEOUT` and `OLLAMA_CHAT_TIMEOUT` (default `300` seconds each). `OLLAMA_CHAT_THINK` (default `false`) controls the Ollama `think` flag so qwen3 does not spend minutes generating hidden reasoning tokens; set it to `true` to enable thinking. Ollama chat options are configurable via `OLLAMA_CHAT_NUM_CTX` (default `4096`), `OLLAMA_CHAT_NUM_PREDICT` (default `512`), and `OLLAMA_CHAT_TEMPERATURE` (default `0.0`).

### Observability (Langfuse)

- Settings: `LANGFUSE_ENABLED` (default `false`; `run-rag-service-python.sh` sets `true`), `LANGFUSE_BASE_URL` (default `http://localhost:3000`), `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_PROJECT_ID` (default `rag-service-python`), `OTEL_SERVICE_NAME` (default `rag-service-python`).
- `tracing.configure_tracing(app, settings)` is a no-op unless enabled with a secret key; otherwise it creates a `TracerProvider` with a `BatchSpanProcessor` OTLPSpanExporter to `{LANGFUSE_BASE_URL}/api/public/otel/v1/traces` with headers `Authorization: Bearer <LANGFUSE_SECRET_KEY>`, `langfuse-project-id: <LANGFUSE_PROJECT_ID>`, `x-langfuse-ingestion-version: 4`, and instruments FastAPI.
- Tracing wrappers in `tracing.py` keep `QaService`/adapters free of OpenTelemetry code: `TracedQaService` emits `ask`, `TracedVectorStore` emits `rag.retrieve` (`retriever`, chunk ids/similarities), `TracedEmbeddingClient` emits `rag.embed` (`embedding`) nested inside retrieval, and `TracedChatClient` emits `rag.generate` (`generation`, `gen_ai.system=ollama`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`/`output_tokens`, prompt and answer). Unit tests use `InMemorySpanExporter` with wrappers around fakes.
- Self-hosted Langfuse UI: `http://localhost:3000`, login `admin@fintech.local` / `adminadmin`; headless-created keys `pk-lf-fintech-local` / `sk-lf-fintech-local`; project id `rag-service-python`.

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
- By default tests use `DeterministicEmbeddingClient` (768-dim hashed bag-of-words), so no Ollama is needed. To test against host Ollama with the real `nomic-embed-text`:
  ```bash
  ./pull-ollama-models.sh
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
