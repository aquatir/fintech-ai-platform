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
- `ollama` — Ollama model runtime
  - Image: `ollama/ollama:0.40.25`
  - Host port: `11434` (override with `OLLAMA_PORT`)
- `ollama-pull` — one-shot job that pulls the `nomic-embed-text` embedding model into Ollama (same model the app uses)

```bash
docker compose up -d      # start Postgres, Ollama, and pull nomic-embed-text
docker compose down       # stop them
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

Both root scripts start Postgres and Ollama via `docker compose`, wait for them to be healthy, wait for the `ollama-pull` job to finish, check Ollama is reachable at `OLLAMA_BASE_URL` (default `http://localhost:11434`), and then start the service:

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
- Uses Spring AI `PgVectorStore` with Ollama embeddings (`nomic-embed-text`, 768 dimensions). Environment overrides: `DB_URL`, `DB_USER`, `DB_PASSWORD`, `OLLAMA_BASE_URL`, `OLLAMA_EMBEDDING_MODEL`, `RAG_POSTGRES_PORT` (compose host port, default `5433`), `OLLAMA_PORT` (compose host port, default `11434`).
- Integration tests use Testcontainers (`pgvector/pgvector:pg19`) through the shared `AbstractIntegrationTest` base class. By default they use an in-test `DeterministicEmbeddingModel` and do not need Ollama. To run them against the Compose Ollama instance with the real `nomic-embed-text` model:
  ```bash
  docker compose up -d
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
- Explicit SQL vector store (`src/rag_service/vector_store.py`) with `psycopg` + `pgvector`; embeddings via direct Ollama HTTP calls (`src/rag_service/embeddings.py`); settings from env (`DB_URL`, `OLLAMA_BASE_URL`, `OLLAMA_EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS`, `RAG_POSTGRES_PORT`, `OLLAMA_PORT`, `RAG_PYTHON_PORT` default `8000`).
- Integration tests live in `tests/integration/` and share Testcontainers/Alembic fixtures in `tests/integration/conftest.py`. Default mode uses `DeterministicEmbeddingClient`; set `TEST_OLLAMA=true` (with `docker compose up -d`) to use the real Compose Ollama `nomic-embed-text` model.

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
