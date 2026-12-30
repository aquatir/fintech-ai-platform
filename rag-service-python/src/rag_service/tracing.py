from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span, Tracer

from rag_service.config import Settings

if TYPE_CHECKING:
    from rag_service.chat import ChatClient, ChatResult
    from rag_service.embeddings import EmbeddingClient
    from rag_service.qa import AskResponse, QaService
    from rag_service.vector_store import Document, Retriever

_TRACE_NAME = "ask"


def is_tracing_enabled(settings: Settings) -> bool:
    return bool(settings.langfuse_enabled and settings.langfuse_secret_key)


def langfuse_headers(settings: Settings) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.langfuse_secret_key}",
        "langfuse-project-id": settings.langfuse_project_id,
        "x-langfuse-ingestion-version": "4",
    }


def build_tracer_provider(settings: Settings) -> TracerProvider:
    provider = TracerProvider(
        resource=Resource.create({"service.name": settings.otel_service_name})
    )
    endpoint = (
        f"{settings.langfuse_base_url.rstrip('/')}/api/public/otel/v1/traces"
    )
    exporter = OTLPSpanExporter(
        endpoint=endpoint,
        headers=langfuse_headers(settings),
    )
    provider.add_span_processor(BatchSpanProcessor(exporter))
    return provider


def configure_tracing(app: FastAPI, settings: Settings) -> TracerProvider | None:
    if not is_tracing_enabled(settings):
        return None

    provider = build_tracer_provider(settings)
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
    return provider


def json_attr(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


@contextmanager
def _langfuse_span(
    tracer: Tracer, name: str, observation_type: str
) -> Iterator[Span]:
    with tracer.start_as_current_span(name) as span:
        span.set_attribute("langfuse.trace.name", _TRACE_NAME)
        span.set_attribute("langfuse.observation.type", observation_type)
        yield span


class TracedEmbeddingClient:
    """EmbeddingClient decorator that emits a `rag.embed` observation."""

    def __init__(self, inner: EmbeddingClient, tracer: Tracer) -> None:
        self._inner = inner
        self._tracer = tracer

    @property
    def dimensions(self) -> int:
        return self._inner.dimensions

    @property
    def model(self) -> str | None:
        model = getattr(self._inner, "model", None)
        return model if isinstance(model, str) else None

    def embed(self, texts: list[str]) -> list[list[float]]:
        with self._embed_span(json_attr(texts)):
            return self._inner.embed(texts)

    def embed_one(self, text: str) -> list[float]:
        with self._embed_span(text):
            return self._inner.embed_one(text)

    @contextmanager
    def _embed_span(self, input_value: str) -> Iterator[None]:
        with _langfuse_span(self._tracer, "rag.embed", "embedding") as span:
            span.set_attribute("langfuse.observation.input", input_value)
            model = self.model
            if model:
                span.set_attribute("langfuse.observation.model.name", model)
            yield


class TracedChatClient:
    """ChatClient decorator that emits a `rag.generate` generation observation."""

    def __init__(self, inner: ChatClient, tracer: Tracer) -> None:
        self._inner = inner
        self._tracer = tracer

    @property
    def model(self) -> str:
        return self._inner.model

    def chat(self, messages: list[dict[str, str]]) -> ChatResult:
        with _langfuse_span(
            self._tracer, "rag.generate", "generation"
        ) as span:
            span.set_attribute("gen_ai.system", "ollama")
            span.set_attribute("gen_ai.request.model", self._inner.model)
            span.set_attribute("langfuse.observation.input", json_attr(messages))
            result = self._inner.chat(messages)
            span.set_attribute("langfuse.observation.output", result.content)
            if result.input_tokens is not None:
                span.set_attribute(
                    "gen_ai.usage.input_tokens", result.input_tokens
                )
            if result.output_tokens is not None:
                span.set_attribute(
                    "gen_ai.usage.output_tokens", result.output_tokens
                )
            return result


class TracedVectorStore:
    """Retriever decorator that emits a `rag.retrieve` retriever observation."""

    def __init__(self, inner: Retriever, tracer: Tracer) -> None:
        self._inner = inner
        self._tracer = tracer

    def similarity_search(self, query: str, top_k: int = 5) -> list[Document]:
        with _langfuse_span(
            self._tracer, "rag.retrieve", "retriever"
        ) as span:
            span.set_attribute(
                "langfuse.observation.input",
                json_attr({"query": query, "top_k": top_k}),
            )
            documents = self._inner.similarity_search(query, top_k=top_k)
            span.set_attribute(
                "langfuse.observation.output",
                json_attr(
                    [
                        {
                            "chunk_id": document.metadata.chunk_id,
                            "page": document.metadata.page,
                            "section_title": document.metadata.section_title,
                            "similarity": document.similarity,
                        }
                        for document in documents
                    ]
                ),
            )
            return documents

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class TracedQaService:
    """QaService decorator that emits the root `ask` observation."""

    def __init__(self, inner: QaService, tracer: Tracer) -> None:
        self._inner = inner
        self._tracer = tracer

    def ask(self, question: str, top_k: int | None = None) -> AskResponse:
        limit = top_k if top_k is not None else self._inner.default_top_k
        with _langfuse_span(self._tracer, "ask", "span") as span:
            span.set_attribute(
                "langfuse.observation.input",
                json_attr({"question": question, "top_k": limit}),
            )
            response = self._inner.ask(question, top_k=top_k)
            span.set_attribute(
                "langfuse.observation.output",
                json_attr(response.model_dump(mode="json")),
            )
            return response
