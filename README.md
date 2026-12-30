# fintech-ai-platform

Learning monorepo for a fintech AI platform: RAG, evals, regulated AI, and agents.

## Directories

- `corpus/` — source regulatory documents for ingestion and evals.
- `rag-service/` — Java 25 / Spring Boot / Spring AI RAG service (Maven, Flyway).
- `rag-service-python/` — Python 3.13 / FastAPI RAG service (`uv`, psycopg + pgvector, Alembic).
- `.agents/plan/` — saved implementation plans.
- `docker-compose.yml` — shared Postgres + pgvector and self-hosted Langfuse (web, worker, ClickHouse, Redis, MinIO, Postgres). Ollama runs natively on the host (`nomic-embed-text` embeddings, `qwen3:0.6b` chat by default).
- `run-rag-service.sh`, `run-rag-service-python.sh` — start the shared infrastructure and one service.
- `pull-ollama-models.sh` — check host Ollama and pull the required models.

## Python RAG service quickstart

### Run the app

The proper way to run the Python RAG service is from the repository root:

```bash
./run-rag-service-python.sh
```

The script starts Postgres and Langfuse with Docker Compose, waits for them to
be healthy, checks that Ollama is running natively on this machine and pulls any
missing models (`nomic-embed-text`, `qwen3:0.6b`), runs `uv sync` and
`uv run alembic upgrade head`, then starts FastAPI on `http://localhost:8000`.
Override defaults with environment variables such as `OLLAMA_CHAT_MODEL`,
`RAG_POSTGRES_PORT`, `OLLAMA_PORT`, `RAG_PYTHON_PORT`, and `LANGFUSE_PORT`.

Prerequisite: install Ollama from <https://ollama.com/download> and keep it
running (open the Ollama app or run `ollama serve`). The app talks to it at
`http://localhost:11434` by default (`OLLAMA_BASE_URL`).

Langfuse is available at `http://localhost:3000` (sign in with
`admin@fintech.local` / `adminadmin`). The first start takes 1–3 minutes while
the Langfuse containers initialize. To disable tracing, set
`LANGFUSE_ENABLED=false` before running the script.

The manual steps below show the individual pieces (useful for debugging or
running ingestion separately). All commands are run from the repository root
unless stated otherwise.

### 1. Start Docker Compose and load Ollama models (manual)

Ollama runs natively on the host (not in Docker), so on macOS it uses the
Apple GPU. Start it once (open the Ollama app or run `ollama serve`), then pull
the models the services use:

```bash
ollama pull nomic-embed-text
ollama pull qwen3:0.6b
ollama list
```

Or let the helper script check and pull both required models:

```bash
./pull-ollama-models.sh
```

It waits for Ollama at `OLLAMA_BASE_URL` (default `http://localhost:11434`),
pulls `nomic-embed-text` and `${OLLAMA_CHAT_MODEL:-qwen3:0.6b}` if missing, and
lists the available models.

Then start Postgres and Langfuse with Docker Compose (run from the repository
root, or pass `-p fintech-ai-platform` / set `COMPOSE_PROJECT_NAME=fintech-ai-platform`
so it uses the same Compose project and volumes as the helper scripts):

```bash
docker compose up -d
docker compose ps
```

Wait until `fintech-langfuse-web` is healthy (the first start can take 1–3
minutes), then prepare the Python service (first time or after
dependency/migration changes):

```bash
cd rag-service-python
uv sync
uv run alembic upgrade head
```

### 2. Dry run ingestion

`--mode=DRY` prints the selected chunks (metadata + text) without touching Postgres or Ollama. `--skip` and `--show` select a slice of chunks:

```bash
cd rag-service-python
uv run ingest-pdf \
  --file=../corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf \
  --mode=DRY \
  --chunk-tokens=500 \
  --chunk-overlap=50 \
  --skip=100 \
  --show=10
```

### 3. Production ingestion

`--mode=PROD` reads and chunks the PDF, registers it in `embedded_files`, embeds the chunks with Ollama, and stores them in `vector_store`. It prints progress (done/total chunks, remaining, elapsed, speed, ETA) every 10 seconds; adjust with `--progress-interval <seconds>`.

```bash
cd rag-service-python
uv run ingest-pdf \
  --file=../corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf \
  --mode=PROD \
  --chunk-tokens=500 \
  --chunk-overlap=50
```

Ingestion is idempotent per `(content_sha256, model_name)`. To ingest with a different embedding model, pass `--model <model-name>` (the model must be pulled into Ollama first). Batches default to 8 chunks; adjust with `--batch-size` and the embedding HTTP timeout with `OLLAMA_EMBEDDING_TIMEOUT` (default `300` seconds). If a batch fails, the partial `embedded_files` row and chunks are cleaned up automatically.

### 4. Delete ingested data

`--mode=DELETE` removes the file's `embedded_files` row(s) and all matching `vector_store` chunks for the selected embedding model, then prints the deleted counts. It accepts the same `--file` parameter and does not parse the PDF:

```bash
cd rag-service-python
uv run ingest-pdf \
  --file=../corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf \
  --mode=DELETE
```

Use `--model <model-name>` if the data was ingested with a non-default embedding model (default is `nomic-embed-text`).

### Observability with Langfuse

Self-hosted Langfuse runs in Docker Compose:

- UI: `http://localhost:3000` (login `admin@fintech.local` / password `adminadmin`)
- `langfuse-web` (port 3000) receives OTLP traces on `/api/public/otel/v1/traces`
- `langfuse-worker` processes ingested events
- `langfuse-clickhouse` stores traces/observations, `langfuse-postgres` stores app metadata, `langfuse-redis` is the job queue, `langfuse-minio` stores uploaded events/media

The FastAPI service sends OpenTelemetry traces to Langfuse when
`LANGFUSE_ENABLED=true` (default in `run-rag-service-python.sh`). The OTLP
exporter uses `LANGFUSE_BASE_URL` (`http://localhost:3000`),
`LANGFUSE_SECRET_KEY` (`sk-lf-fintech-local`), and `LANGFUSE_PROJECT_ID`
(`rag-service-python`). Each `POST /ask` produces one trace with `rag.embed`,
`rag.retrieve`, and `rag.generate` observations, including the question,
retrieved chunks, prompt, answer, token usage, and latency.

```bash
./run-rag-service-python.sh
curl -sS --max-time 300 -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "What is the total possible legal time for an SCT Inst Transaction?", "top_k": 5}' | python3 -m json.tool
# Open http://localhost:3000 -> Traces
```

The data is persisted in Docker volumes (`langfuse_*`). To reset it, stop the
stack and remove the volumes with `docker compose down -v`.

### Performance notes

- Ollama now runs natively on the macOS host, so inference uses the Apple GPU (Metal) instead of a Linux VM in Docker.
- The default chat model is `qwen3:0.6b` (~520 MB), much faster than `qwen3:1.7b` on this machine.
- `POST /ask` passes Ollama `options`: `num_ctx=4096`, `num_predict=512`, and `temperature=0.0` (override with `OLLAMA_CHAT_NUM_CTX`, `OLLAMA_CHAT_NUM_PREDICT`, `OLLAMA_CHAT_TEMPERATURE`).
- `default_top_k` is `5`; reduce it with `top_k` (`2`–`3`) for `/ask` if you want less prompt prefill, or ingest smaller chunks (`--chunk-tokens 300`).
- `OLLAMA_CHAT_THINK=false` (default) disables qwen3 thinking; set `OLLAMA_CHAT_THINK=true` if you want the reasoning trace.

## AI plans

- `ai-plan.md` — 14-week Java / Spring AI plan.
- `ai-plan-python.md` — 14-week Python / FastAPI plan.

## License

MIT — see `LICENSE`.
