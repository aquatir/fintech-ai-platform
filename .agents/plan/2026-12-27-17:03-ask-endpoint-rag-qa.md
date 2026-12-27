# Plan: Add POST /ask RAG Q&A endpoint to rag-service-python

## Goal

Implement the Week 1 `POST /ask` endpoint from `ai-plan-python.md`: embed the
question with Ollama `nomic-embed-text`, retrieve top-K chunks from
`public.vector_store` with pgvector cosine distance, build an explicit RAG
prompt requiring inline `[chunk_id]` citations, call Ollama `/api/chat`
(default `qwen3:1.7b`), and return a structured JSON response with citations.

## Steps

1. Update `docker-compose.yml` `ollama-pull` to pull both `nomic-embed-text`
   and `${OLLAMA_CHAT_MODEL:-qwen3:1.7b}`.
2. Add `ollama_chat_model = "qwen3:1.7b"` and `default_top_k = 5` to `Settings`
   in `rag-service-python/src/rag_service/config.py`.
3. Create `rag-service-python/src/rag_service/chat.py` with `ChatClient`
   protocol and `OllamaChatClient` calling `POST /api/chat` (`stream: False`).
4. Create `rag-service-python/src/rag_service/qa.py` with `AskRequest`
   (`question` non-empty, `top_k` 1..20 default 5), `Citation`, `AskResponse`,
   `build_messages`, `QaService.ask` (skip chat when retrieval is empty).
5. Update `rag-service-python/src/rag_service/main.py` with `lifespan`
   initialization on `app.state`, `get_qa_service` dependency, and
   `POST /ask` endpoint.
6. Add unit tests `tests/unit/test_qa.py` and integration tests
   `tests/integration/test_ask_integration.py`; update `conftest.py` with
   `DeterministicChatClient`, `chat_client`, `qa_service`, and override
   `get_qa_service` in `api_client`.
7. Update `rag-service-python/AGENTS.md` with `POST /ask`,
   `OLLAMA_CHAT_MODEL` default `qwen3:1.7b`, and curl example.

## Verification

From `rag-service-python/`:
- `uv run pytest tests/unit`
- `uv run pytest`

End-to-end from repo root:
- `docker compose up -d`
- `docker compose logs -f ollama-pull` until both models are pulled
- from `rag-service-python/`:
  - `uv run alembic upgrade head`
  - `uv run ingest-pdf --file=../corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf --mode=PROD`
  - `uv run uvicorn rag_service.main:app --port 8000`
- `curl -s -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "What is the target maximum execution time for an SCT Inst Transaction?", "top_k": 5}' | jq .`

Expected: HTTP 200 JSON with `answer` mentioning the execution time and inline
`[chunk-000xx]` citations, `citations` with chunk/file/page/section_title/
similarity/excerpt, and `model: "qwen3:1.7b"`.
