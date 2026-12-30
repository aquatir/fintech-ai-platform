from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from opentelemetry import trace

from rag_service.chat import OllamaChatClient
from rag_service.config import Settings, get_settings
from rag_service.embeddings import OllamaEmbeddingClient
from rag_service.qa import AskRequest, AskResponse, QaService
from rag_service.tracing import (
    TracedChatClient,
    TracedEmbeddingClient,
    TracedQaService,
    TracedVectorStore,
    configure_tracing,
)
from rag_service.vector_store import PgVectorStore


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    tracer = trace.get_tracer("rag_service")
    raw_embedding_client = OllamaEmbeddingClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_embedding_model,
        dimensions=settings.embedding_dimensions,
        timeout=settings.ollama_embedding_timeout,
    )
    raw_chat_client = OllamaChatClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_chat_model,
        timeout=settings.ollama_chat_timeout,
        think=settings.ollama_chat_think,
        num_ctx=settings.ollama_chat_num_ctx,
        num_predict=settings.ollama_chat_num_predict,
        temperature=settings.ollama_chat_temperature,
    )
    embedding_client = TracedEmbeddingClient(raw_embedding_client, tracer)
    chat_client = TracedChatClient(raw_chat_client, tracer)
    vector_store = TracedVectorStore(
        PgVectorStore(settings.db_url, embedding_client), tracer
    )
    app.state.qa_service = TracedQaService(
        QaService(
            vector_store=vector_store,
            chat_client=chat_client,
            default_top_k=settings.default_top_k,
        ),
        tracer,
    )
    app.state.embedding_client = raw_embedding_client
    app.state.chat_client = raw_chat_client
    try:
        yield
    finally:
        raw_embedding_client.close()
        raw_chat_client.close()
        tracer_provider = getattr(app.state, "tracer_provider", None)
        if tracer_provider is not None:
            tracer_provider.shutdown()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="rag-service-python", lifespan=lifespan)
    app.state.tracer_provider = configure_tracing(app, settings)
    return app


app = create_app()


def get_qa_service(request: Request) -> QaService | TracedQaService:
    return request.app.state.qa_service


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/hello", response_class=PlainTextResponse)
def hello() -> str:
    return "Hello, World"


@app.post("/ask", response_model=AskResponse)
def ask(
    payload: AskRequest,
    qa_service: QaService | TracedQaService = Depends(get_qa_service),
) -> AskResponse:
    try:
        return qa_service.ask(payload.question, top_k=payload.top_k)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=504, detail="Ollama request timed out"
        ) from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Ollama returned HTTP {exc.response.status_code}",
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=503, detail="Ollama is unreachable"
        ) from exc
