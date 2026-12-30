# Plan: Host Ollama + faster `/ask` + self-hosted Langfuse tracing

Date: 2026-12-30 16:30
Repo root: `/Users/pavel/projects/fintech-ai-platform`

## Goal

1. Remove the Dockerized Ollama service (`ollama`, `ollama-pull`, `ollama_data`) from `docker-compose.yml`. Ollama runs natively on the host at `http://localhost:11434` (override with `OLLAMA_BASE_URL`). The run scripts check that Ollama is reachable and pull any missing required models (`nomic-embed-text`, `${OLLAMA_CHAT_MODEL:-qwen3:0.6b}`).
2. Speed up `POST /ask`:
   - Default chat model: `qwen3:0.6b` (was `qwen3:1.7b`).
   - Default `top_k`: `5` (unchanged; local Ollama is fast enough).
   - `OllamaChatClient` sends `options`: `num_ctx=4096`, `num_predict=512`, `temperature=0.0` (configurable via `OLLAMA_CHAT_NUM_CTX`, `OLLAMA_CHAT_NUM_PREDICT`, `OLLAMA_CHAT_TEMPERATURE`).
   - `OllamaChatClient` parses `prompt_eval_count` / `eval_count` and `ChatClient.chat` returns a `ChatResult` (or the chat client exposes usage) so tracing can record token usage.
3. Self-hosted Langfuse in `docker-compose.yml`:
   - Services: `langfuse-web` (host port `${LANGFUSE_PORT:-3000}:3000`), `langfuse-worker`, `langfuse-clickhouse`, `langfuse-redis`, `langfuse-minio`, `langfuse-postgres`.
   - Headless initialization env vars on `langfuse-web`: org `fintech-org`, project `rag-service-python`, public key `pk-lf-fintech-local`, secret key `sk-lf-fintech-local`, user `admin@fintech.local` / password `adminadmin`.
   - Healthcheck on `langfuse-web` (`GET /api/public/health`).
4. OpenTelemetry tracing in `rag-service-python` exported to Langfuse via OTLP/HTTP:
   - Dependencies: `opentelemetry-api`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`, `opentelemetry-instrumentation-fastapi`.
   - Settings: `langfuse_enabled: bool = False`, `langfuse_base_url: str = "http://localhost:3000"`, `langfuse_public_key: str = ""`, `langfuse_secret_key: str = ""`, `otel_service_name: str = "rag-service-python"`.
   - `tracing.py`: configures `TracerProvider` with `BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{langfuse_base_url}/api/public/otel/v1/traces", headers={Authorization: Basic base64(public:secret), "x-langfuse-ingestion-version": "4"}))`, instruments FastAPI. No-op when `langfuse_enabled` is false or keys are missing.
   - `QaService.ask` emits a trace `ask` span with children:
     - `rag.embed` (`langfuse.observation.type=embedding`, model, input text)
     - `rag.retrieve` (`langfuse.observation.type=retriever`, top_k, chunk ids/similarities)
     - `rag.generate` (`langfuse.observation.type=generation`, `gen_ai.system=ollama`, `gen_ai.request.model`, `gen_ai.request.temperature`, `gen_ai.request.max_tokens`, prompt/completion messages as `langfuse.observation.input`/`output`, `gen_ai.usage.input_tokens`/`output_tokens`).
   - The trace root `ask` span sets `langfuse.trace.input` (question/top_k), `langfuse.trace.output` (answer/citations), `langfuse.trace.name=ask`.
5. Update `run-rag-service-python.sh`:
   - Export `LANGFUSE_ENABLED=true`, `LANGFUSE_BASE_URL=http://localhost:${LANGFUSE_PORT:-3000}`, `LANGFUSE_PUBLIC_KEY=pk-lf-fintech-local`, `LANGFUSE_SECRET_KEY=sk-lf-fintech-local`.
   - `docker compose up -d --remove-orphans` (removes old `fintech-ollama` container), wait for `postgres` and `langfuse-web` healthy.
   - Verify host Ollama reachable at `OLLAMA_BASE_URL`; if `ollama` CLI exists, pull missing required models (`nomic-embed-text`, `${OLLAMA_CHAT_MODEL:-qwen3:0.6b}`); otherwise check `/api/tags` and print a clear error if a model is missing.
   - Print Langfuse UI URL and credentials at startup.
6. Update `pull-ollama-models.sh` to operate on the host `ollama` CLI (no Docker exec) and pull `nomic-embed-text` + `${OLLAMA_CHAT_MODEL:-qwen3:0.6b}`.
7. Update `run-rag-service.sh` (Java) to stop waiting for Compose Ollama / `ollama-pull`, check host Ollama and pull missing `nomic-embed-text`.
8. Documentation: update `README.md`, `AGENTS.md`, `rag-service-python/AGENTS.md`, `rag-service/AGENTS.md` with local Ollama model pull instructions, Langfuse usage/credentials/URL, new model default, and performance notes.
9. Tests: update unit tests for new options/defaults and add OTel `InMemorySpanExporter` tests for spans (`rag.embed`, `rag.retrieve`, `rag.generate`, attributes). Run `uv run pytest tests/unit` and full `uv run pytest` (Docker running).

## Files to modify / create

- `docker-compose.yml`
- `run-rag-service-python.sh`
- `run-rag-service.sh`
- `pull-ollama-models.sh`
- `README.md`, `AGENTS.md`, `rag-service-python/AGENTS.md`, `rag-service/AGENTS.md`
- `rag-service-python/pyproject.toml` (+ regenerate `uv.lock`)
- `rag-service-python/src/rag_service/config.py`
- `rag-service-python/src/rag_service/chat.py`
- `rag-service-python/src/rag_service/vector_store.py` (optional helper for retrieval span)
- `rag-service-python/src/rag_service/qa.py`
- `rag-service-python/src/rag_service/tracing.py` (new)
- `rag-service-python/src/rag_service/main.py`
- `rag-service-python/tests/unit/test_qa.py`
- `rag-service-python/tests/unit/test_tracing.py` (new)
- `rag-service-python/tests/integration/conftest.py` (adapt to `ChatResult` if needed)

## Verification

- `cd rag-service-python && uv sync && uv run pytest tests/unit` passes.
- `docker compose config` valid.
- Host Ollama has `nomic-embed-text` and `qwen3:0.6b` pulled.
- `./run-rag-service-python.sh` starts Postgres + Langfuse, waits for healthy, pulls/checks models, applies migrations, starts FastAPI on 8000, prints Langfuse URL/credentials.
- `curl -sS --max-time 300 -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "What is the total possible legal time for an SCT Inst Transaction?", "top_k": 5}'` returns quickly with answer + citations.
- `http://localhost:3000` shows the trace with `rag.embed`, `rag.retrieve`, `rag.generate` observations, prompt, chunks, answer, token usage.
- `uv run pytest` (unit + integration) passes.
