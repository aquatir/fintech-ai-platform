# Plan: rag-service-python (uv + FastAPI + Alembic + pgvector) and AI plan updates

## Goal

1. Create `rag-service-python/` alongside `rag-service/`, sharing the root `docker-compose.yml` (pgvector Postgres + Ollama with `nomic-embed-text`).
2. Use `uv` (Python 3.13), FastAPI, `psycopg` + `pgvector`, `httpx` (direct Ollama HTTP calls, no AI framework magic), Alembic migrations, pytest + Testcontainers.
3. Mirror the existing schema: `V1` equivalent enables `vector`; `V2` equivalent creates `public.vector_store` (`id uuid`, `content text`, `metadata json`, `embedding vector(768)`) and HNSW index `spring_ai_vector_index`.
4. Expose `GET /hello` returning `Hello, World`.
5. Add unit tests (`pytest tests/unit`, no Docker) and integration tests (`pytest`, Testcontainers `pgvector/pgvector:pg19`, Alembic migrations, vector add/search, `/hello` HTTP). Shared integration fixtures live in `tests/integration/conftest.py`; individual test files never manage Docker containers.
6. Add `run-rag-service-python.sh`, add `rag-service-python` to `fintech-ai-platform.code-workspace`, add Python entries to `.gitignore`, add `rag-service-python/AGENTS.md`, update root `AGENTS.md`.
7. Create `ai-plan-python.md`: Python-centered copy of `ai-plan.md` (uv, FastAPI, psycopg + pgvector, Alembic, pytest, direct model APIs, Presidio in-process, Ragas, Python MCP SDK, Temporal Python SDK).
8. Update `ai-plan.md`: Java-only (remove Kotlin and Gradle references; Java 25 + Maven + JUnit).

## Files to create / modify

### rag-service-python/.python-version
```
3.13
```

### rag-service-python/pyproject.toml
- Project name `rag-service-python`, version `0.1.0`, requires Python `>=3.13,<3.14`.
- Hatchling build backend; wheel packages `src/rag_service`.
- Dependencies: `alembic`, `fastapi`, `httpx`, `pgvector`, `psycopg[binary]`, `pydantic-settings`, `sqlalchemy`, `uvicorn[standard]`.
- Dev dependency group: `pytest`, `testcontainers[postgres]`.
- Pytest config: `pythonpath = ["src"]`, `testpaths = ["tests"]`.

### rag-service-python/src/rag_service/config.py
- `Settings(BaseSettings)` with env-driven fields:
  - `db_url` (env `DB_URL`, default `postgresql://rag:rag@localhost:5433/rag`)
  - `ollama_base_url` (env `OLLAMA_BASE_URL`, default `http://localhost:11434`)
  - `ollama_embedding_model` (env `OLLAMA_EMBEDDING_MODEL`, default `nomic-embed-text`)
  - `embedding_dimensions` (env `EMBEDDING_DIMENSIONS`, default `768`)
- `sqlalchemy_database_url` property converts `postgresql://` to `postgresql+psycopg://`.
- `get_settings()` (cached) and `Settings` usable directly.

### rag-service-python/src/rag_service/embeddings.py
- `EmbeddingClient` Protocol: `dimensions`, `embed(texts) -> list[list[float]]`, `embed_one(text) -> list[float]`.
- `OllamaEmbeddingClient`: uses `httpx.Client`; `POST {base_url}/api/embed` with `{"model": model, "input": texts}`; validates response length; supports fallback `embedding` key; `close()`.

### rag-service-python/src/rag_service/vector_store.py
- `Document` dataclass (kw_only): `content: str`, `id: UUID = uuid4()`, `metadata: dict = {}`, `similarity: float | None = None`.
- `PgVectorStore(db_url, embedding_client)`:
  - `_connect()` uses `psycopg.connect(db_url, row_factory=dict_row)` and `register_vector(conn)`.
  - `add(documents)` embeds contents, validates dimensions, inserts `(id, content, metadata, embedding)` into `public.vector_store` using `psycopg.types.json.Json`.
  - `similarity_search(query, top_k=5)` embeds query, selects `id, content, metadata, 1 - (embedding <=> %s::vector) AS similarity`, orders by `embedding <=> %s::vector`, limits `top_k`, returns `Document`s.

### rag-service-python/src/rag_service/main.py
- `app = FastAPI(title="rag-service-python")`
- `@app.get("/hello", response_class=PlainTextResponse)` `hello() -> str` returns `"Hello, World"`.

### rag-service-python/alembic.ini, alembic/env.py, alembic/script.py.mako
- `script_location = alembic`, `prepend_sys_path = .`.
- `env.py` builds SQLAlchemy URL from `Settings().sqlalchemy_database_url`, supports offline/online migrations, `target_metadata = None`.

### rag-service-python/alembic/versions/0001_enable_pgvector.py
- revision `0001_enable_pgvector`, down_revision None.
- upgrade: `CREATE EXTENSION IF NOT EXISTS vector`; downgrade: `DROP EXTENSION IF EXISTS vector`.

### rag-service-python/alembic/versions/0002_create_vector_store.py
- revision `0002_create_vector_store`, down_revision `0001_enable_pgvector`.
- upgrade: `CREATE TABLE IF NOT EXISTS public.vector_store (id uuid PRIMARY KEY, content text, metadata json, embedding vector(768))`; `CREATE INDEX IF NOT EXISTS spring_ai_vector_index ON public.vector_store USING hnsw (embedding vector_cosine_ops)`.
- downgrade: drop index then table.

### rag-service-python/tests/unit/test_hello.py
- Calls `hello()` directly, asserts `"Hello, World"`. No Docker/DB.

### rag-service-python/tests/integration/conftest.py
- `DeterministicEmbeddingClient` (768-dim hashed bag-of-words normalized vectors, sha256 token hashing).
- Session fixture `postgres_container`: `PostgresContainer("pgvector/pgvector:pg19")` context manager.
- Session fixture `database_url`: builds psycopg URL from container host/port/credentials; runs `alembic upgrade head` with `DB_URL` env set to that URL (restores env afterwards).
- Session fixture `embedding_client`: if `TEST_OLLAMA=true`, returns real `OllamaEmbeddingClient` using `Settings`; otherwise `DeterministicEmbeddingClient`.
- Session fixture `vector_store`: `PgVectorStore(database_url, embedding_client)`.
- Session fixture `api_client`: FastAPI `TestClient(app)`.

### rag-service-python/tests/integration/test_hello_integration.py
- `GET /hello` → 200, body `Hello, World`.

### rag-service-python/tests/integration/test_migrations_integration.py
- Verifies `vector` extension installed; `vector_store.embedding` type is `vector(768)` and 4 expected columns exist; index `spring_ai_vector_index` exists with `USING hnsw`.

### rag-service-python/tests/integration/test_vector_store_integration.py
- Adds `Document(content="pgvector stores embeddings for retrieval", metadata={"source": "test"})`; `similarity_search("pgvector embeddings", top_k=5)` returns doc id, content, metadata, non-null similarity.

### run-rag-service-python.sh (repo root, executable)
- Exports `OLLAMA_BASE_URL` default `http://localhost:${OLLAMA_PORT:-11434}`.
- `docker compose up -d`; wait Postgres healthy (60s), Ollama healthy (120s), `ollama-pull` exited 0 (600s); check `curl $OLLAMA_BASE_URL/api/tags`.
- `cd rag-service-python`; `uv sync`; `uv run alembic upgrade head`; `exec uv run uvicorn rag_service.main:app --host 0.0.0.0 --port ${RAG_PYTHON_PORT:-8000}`.

### fintech-ai-platform.code-workspace
Add folder `{"name": "rag-service-python", "path": "rag-service-python"}`.

### .gitignore
Add Python entries: `__pycache__/`, `*.py[cod]`, `.venv/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `*.egg-info/`, `dist/`.

### rag-service-python/AGENTS.md
Stack; commands (`uv run pytest tests/unit` after every change; `uv run pytest` after big work; `uv run alembic upgrade head`; `uv run uvicorn rag_service.main:app`); integration rules (all integration tests under `tests/integration`, fixtures in `conftest.py`, never manage containers in individual tests; `TEST_OLLAMA=true` switches to real Ollama); migrations rules (immutable revisions, schema must match rag-service `vector_store`, dimensions 768).

### AGENTS.md (root)
- Workspace roots include `rag-service-python`.
- Services section adds `rag-service-python` commands and notes shared compose/schema; testing quick reference.
- Plans section unchanged.

### ai-plan-python.md
- Full Python-centered rewrite of `ai-plan.md`: same phases/weeks/keystones, Python 3.13 + uv + FastAPI, psycopg + pgvector, Alembic, httpx/direct provider SDKs, Pydantic structured outputs, pytest eval harness, OpenTelemetry Python + Langfuse, Presidio in-process, Ragas, Python MCP SDK (`mcp`), Temporal Python SDK (`temporalio`), Python code snippets, Python commands, Python reading links.

### ai-plan.md
- Replace all Kotlin/Gradle references with Java 25 + Maven + JUnit:
  - JVM stack: Java + Spring AI; eval harness Java/JUnit; evals module; `RetrievalEvalTest.java`; `mvn -f evals/pom.xml test` (or `cd evals && mvn test`); Java judges; KycDecision Java record; Temporal Java SDK.
  - Ensure no "Kotlin" or "Gradle" remains.

## Verification

From `/Users/pavel/projects/fintech-ai-platform/rag-service-python`:
1. `uv sync` resolves Python 3.13 and dependencies, writes `uv.lock`.
2. `uv run pytest tests/unit` → unit tests pass, no Docker used.
3. `uv run pytest` → unit + integration tests pass (Testcontainers `pgvector/pgvector:pg19`, Alembic migrations, index check, vector store add/search, `/hello` HTTP).
4. `bash -n ../run-rag-service-python.sh` → syntax OK.
5. `grep -nE "Kotlin|Gradle" ai-plan.md` → no matches; `ai-plan-python.md` exists and is Python-centered.
