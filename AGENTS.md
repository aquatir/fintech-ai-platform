# AGENTS.md

## Repository overview

`fintech-ai-platform` is a monorepo for the fintech AI platform. It is a VS Code multi-root workspace (`fintech-ai-platform.code-workspace`) with four roots:

- `.` — repository root: shared infrastructure (`docker-compose.yml`), docs, plans, and future services.
- `rag-service` — Java / Spring Boot RAG service (Spring AI PGVector `VectorStore`, Flyway, Postgres + pgvector). See `rag-service/AGENTS.md` for service-specific rules.
- `rag-service-python` — Python RAG service (uv, FastAPI, explicit psycopg + pgvector SQL, httpx → Ollama `/api/embed`, Alembic). Shares the same `docker-compose.yml` and database schema as `rag-service`. See `rag-service-python/AGENTS.md` for service-specific rules.
- `corpus` — source regulatory documents for RAG ingestion and evals (currently `corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf`). Commit raw source documents here; do not commit derived extracted text or embeddings.

## Shared infrastructure

`docker-compose.yml` at the repository root starts:

- `postgres` — PostgreSQL with the `pgvector` extension
  - Image: `pgvector/pgvector:pg19`
  - Database: `rag`, user: `rag`, password: `rag`
  - Host port: `5433` (override with `RAG_POSTGRES_PORT`)
- Langfuse (self-hosted observability): `langfuse-web` (host port `3000`, override with `LANGFUSE_PORT`), `langfuse-worker`, `langfuse-clickhouse`, `langfuse-redis`, `langfuse-minio` (host port `9090`), `langfuse-postgres`
  - Headless initialization creates org `fintech-org`, project `rag-service-python` (ID `rag-service-python`, public key `pk-lf-fintech-local`, secret key `sk-lf-fintech-local`), user `admin@fintech.local` / `adminadmin`
  - UI: `http://localhost:3000`; OTLP endpoint: `http://localhost:3000/api/public/otel/v1/traces`

Ollama runs natively on the host (not in Docker) at `http://localhost:11434` (override with `OLLAMA_PORT`). Required models: `nomic-embed-text` (embeddings) and `qwen3:0.6b` (chat default). `./pull-ollama-models.sh` checks host Ollama and pulls missing models.

```bash
docker compose up -d      # start Postgres and Langfuse
docker compose down       # stop them
./pull-ollama-models.sh   # ensure Ollama has nomic-embed-text and qwen3:0.6b
```

Both services share the same schema, defined idempotently in two migration tools:

- Java (`rag-service`): Flyway in `rag-service/src/main/resources/db/migration/`
  - `V1__enable_pgvector.sql` enables the `vector` extension.
  - `V2__create_vector_store.sql` creates the `vector_store` table (`embedding vector(768)`) and the HNSW cosine index `spring_ai_vector_index`.
- Python (`rag-service-python`): Alembic in `rag-service-python/alembic/versions/`
  - `0001_enable_pgvector.py` enables the `vector` extension.
  - `0002_create_vector_store.py` creates the same `vector_store` table and HNSW index.
  - `0003_create_embedded_files.py` creates `embedded_files` (`id`, unique `file_name`, `content_sha256`, `stored_at`) for Python ingestion bookkeeping. Each vector chunk references its file via `metadata.file_id`.

Spring AI's `PgVectorStore` runs with `initialize-schema: false` and validates the Flyway-created schema on startup.

## Running the services

Both root scripts start the required Docker Compose services, wait for them to be healthy, run `./pull-ollama-models.sh` to check host Ollama at `OLLAMA_BASE_URL` (default `http://localhost:11434`) and pull missing models, and then start the service. `run-rag-service-python.sh` also sets `LANGFUSE_ENABLED=true` and Langfuse credentials and prints the Langfuse UI URL/credentials. `run-rag-service.sh` starts only `postgres` from Compose.

```bash
./run-rag-service.sh          # Java / Spring Boot service on http://localhost:8080
./run-rag-service-python.sh   # Python / FastAPI service on http://localhost:8000 (runs Alembic first)
```

## Services

### rag-service

```bash
cd rag-service
mvn test                  # unit tests only
mvn verify                # unit tests + integration tests (requires Docker)
mvn spring-boot:run       # run locally (requires Postgres from docker-compose.yml)
```

- `GET /hello` returns `Hello, World`.
- Uses Spring AI `PgVectorStore` with Ollama embeddings (`nomic-embed-text`, 768 dimensions). Environment overrides: `DB_URL`, `DB_USER`, `DB_PASSWORD`, `OLLAMA_BASE_URL`, `OLLAMA_EMBEDDING_MODEL`, `RAG_POSTGRES_PORT` (compose host port, default `5433`), `OLLAMA_PORT` (host Ollama port, default `11434`).
- Integration tests use Testcontainers (`pgvector/pgvector:pg19`) through the shared `AbstractIntegrationTest` base class. By default they use an in-test `DeterministicEmbeddingModel` and do not need Ollama. To run them against host Ollama with the real `nomic-embed-text` model:
  ```bash
  ./pull-ollama-models.sh
  cd rag-service && mvn verify -Dtest.ollama=true
  ```
  (`TEST_OLLAMA=true` env var works too; uses `OLLAMA_BASE_URL`, default `http://localhost:11434`.)

### rag-service-python

```bash
cd rag-service-python
uv sync                         # install dependencies / update uv.lock
uv run pytest tests/unit        # unit tests only (no Docker)
uv run pytest                   # unit + integration tests (requires Docker)
uv run alembic upgrade head     # apply migrations
uv run uvicorn rag_service.main:app --port 8000
```

- `GET /hello` returns `Hello, World`.
- Explicit SQL vector store (`src/rag_service/vector_store.py`) with `psycopg` + `pgvector`; embeddings via direct Ollama HTTP calls (`src/rag_service/embeddings.py`) to host Ollama; settings from env (`DB_URL`, `OLLAMA_BASE_URL`, `OLLAMA_EMBEDDING_MODEL`, `OLLAMA_CHAT_MODEL` default `qwen3:0.6b`, `OLLAMA_CHAT_NUM_CTX`, `OLLAMA_CHAT_NUM_PREDICT`, `OLLAMA_CHAT_TEMPERATURE`, `EMBEDDING_DIMENSIONS`, `DEFAULT_TOP_K` default `5`, `RAG_POSTGRES_PORT`, `OLLAMA_PORT`, `RAG_PYTHON_PORT` default `8000`, `LANGFUSE_ENABLED`, `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_PROJECT_ID`, `OTEL_SERVICE_NAME`).
- `POST /ask` emits OpenTelemetry spans (`ask` -> `rag.retrieve` (with nested `rag.embed`) and `rag.generate`) via protocol-preserving wrappers in `src/rag_service/tracing.py` composed in `main.py`; when `LANGFUSE_ENABLED=true` they are exported over OTLP/HTTP to self-hosted Langfuse at `http://localhost:3000/api/public/otel/v1/traces`. FastAPI is auto-instrumented for HTTP spans.
- Integration tests live in `tests/integration/` and share Testcontainers/Alembic fixtures in `tests/integration/conftest.py`. Default mode uses `DeterministicEmbeddingClient`; set `TEST_OLLAMA=true` (with host Ollama running and models pulled via `./pull-ollama-models.sh`) to use the real host Ollama `nomic-embed-text` model.

## Plans

This section defines how plans must be written, stored, and executed.

### Writing plans

Plans must be **full and comprehensively written, assuming a smaller model will read and execute them**. The execution model may not have access to the conversation that produced the plan, so the plan must be self-contained:

- State the goal and the exact scope in plain language.
- List every file to create or modify using its full path relative to the repository root.
- Include **complete, copy-pasteable code and configuration** (full file contents where practical), not descriptions or sketches. A smaller model should be able to apply the plan mechanically without making design decisions.
- Include exact dependency names, artifact IDs, and versions.
- Include exact shell commands to run, and say from which directory each command must be run.
- List verification steps and the expected result of each (for example, which tests should run and pass).
- Call out ordering constraints and any manual prerequisites (for example, Docker must be running, or a previous step must be completed first).
- Avoid ambiguity: no "add appropriate tests", no "configure as needed", no implicit assumptions. If something is not in the plan, the executor must not invent it.
- If the plan updates a file that already exists, include the exact old text and the exact new text, or provide the complete new contents of the file.

### Saving plans before execution

**Before executing any plan, save the full plan into the `.agents/plan/` folder.**

- File name format: `yyyy-mm-dd-hh:mm-<short-description>.md`
- Example: `.agents/plan/2026-12-22-16:26-rag-service-and-repo-setup.md`
- The file must contain the complete plan that will be executed (goal, steps, files, code, commands, verification).
- Only after the plan file is saved may implementation begin.
