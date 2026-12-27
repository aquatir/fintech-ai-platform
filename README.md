# fintech-ai-platform

Learning monorepo for a fintech AI platform: RAG, evals, regulated AI, and agents.

## Directories

- `corpus/` — source regulatory documents for ingestion and evals.
- `rag-service/` — Java 25 / Spring Boot / Spring AI RAG service (Maven, Flyway).
- `rag-service-python/` — Python 3.13 / FastAPI RAG service (`uv`, psycopg + pgvector, Alembic).
- `.agents/plan/` — saved implementation plans.
- `docker-compose.yml` — shared Postgres + pgvector and Ollama (`nomic-embed-text` embeddings, `qwen3:1.7b` chat by default).
- `run-rag-service.sh`, `run-rag-service-python.sh` — start the shared infrastructure and one service.

## Python RAG service quickstart

### Run the app

The proper way to run the Python RAG service is from the repository root:

```bash
./run-rag-service-python.sh
```

The script starts Postgres + Ollama with Docker Compose, waits for them to be
healthy, waits for the model pull job, verifies Ollama is reachable, runs
`uv sync` and `uv run alembic upgrade head`, then starts FastAPI on
`http://localhost:8000`. Override defaults with environment variables such as
`OLLAMA_CHAT_MODEL`, `RAG_POSTGRES_PORT`, `OLLAMA_PORT`, and `RAG_PYTHON_PORT`.

The manual steps below show the individual pieces (useful for debugging or
running ingestion separately). All commands are run from the repository root
unless stated otherwise.

### 1. Start Docker Compose and load models (manual)

Run Compose from the repository root (or pass `-p fintech-ai-platform` / set
`COMPOSE_PROJECT_NAME=fintech-ai-platform`) so it uses the same Compose project
and volumes as the helper scripts:

```bash
docker compose up -d
```

The one-shot `ollama-pull` service automatically pulls the embedding model
(`nomic-embed-text`) and the chat model (`${OLLAMA_CHAT_MODEL:-qwen3:1.7b}`).
Ollama defaults to `OLLAMA_MAX_LOADED_MODELS=2` and `OLLAMA_KEEP_ALIVE=10m` so
both embedding and chat models stay warm. This requires Docker Desktop memory
of at least 6 GB; if Docker has only ~3 GB, restart Ollama with
`OLLAMA_MAX_LOADED_MODELS=1` to avoid OOM kills.
Wait for it to finish and verify the models:

```bash
docker compose logs -f ollama-pull
docker compose exec ollama ollama list
```

Or pull both models explicitly with the shell script:

```bash
./pull-ollama-models.sh
```

It starts Ollama if needed, waits for it to be healthy, pulls
`nomic-embed-text` and `${OLLAMA_CHAT_MODEL:-qwen3:1.7b}`, and lists the
available models.

Then prepare the Python service (first time or after dependency/migration changes):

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

Ingestion is idempotent per `(content_sha256, model_name)`. To ingest with a different embedding model, pass `--model <model-name>` (the model must be pulled into Ollama first). On CPU-only Docker, batches default to 8 chunks; adjust with `--batch-size` and the embedding HTTP timeout with `OLLAMA_EMBEDDING_TIMEOUT` (default `300` seconds). If a batch fails, the partial `embedded_files` row and chunks are cleaned up automatically.

### 4. Delete ingested data

`--mode=DELETE` removes the file's `embedded_files` row(s) and all matching `vector_store` chunks for the selected embedding model, then prints the deleted counts. It accepts the same `--file` parameter and does not parse the PDF:

```bash
cd rag-service-python
uv run ingest-pdf \
  --file=../corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf \
  --mode=DELETE
```

Use `--model <model-name>` if the data was ingested with a non-default embedding model (default is `nomic-embed-text`).

### Performance notes

- Retrieval (embedding + HNSW search) is fast; most of the latency is Ollama running the chat model on CPU.
- Docker Desktop is configured for 6 CPUs / 6 GB RAM (check with `docker info`). With both models kept loaded, `/ask` avoids reloading the 1.9 GB chat model and 0.4 GB embedding model on each request. If you reduce Docker memory below 6 GB, set `OLLAMA_MAX_LOADED_MODELS=1`.
- `OLLAMA_CHAT_THINK=false` (default) disables qwen3 thinking; set `OLLAMA_CHAT_THINK=true` if you want the reasoning trace (slower on CPU).
- Reduce prompt size with `top_k` (`2`–`3`) for `/ask`, or ingest smaller chunks (`--chunk-tokens 300`).

## AI plans

- `ai-plan.md` — 14-week Java / Spring AI plan.
- `ai-plan-python.md` — 14-week Python / FastAPI plan.

## License

MIT — see `LICENSE`.
