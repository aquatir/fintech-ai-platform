import json
import uuid

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)

from rag_service.chat import ChatResult
from rag_service.config import Settings
from rag_service.metadata import ChunkMetadata
from rag_service.qa import QaService
from rag_service.tracing import (
    configure_tracing,
    is_tracing_enabled,
    json_attr,
    langfuse_headers,
)
from rag_service.vector_store import Document


class FakeVectorStore:
    embedding_model = "nomic-embed-text"

    def __init__(self, documents: list[Document]) -> None:
        self._documents = documents

    def embed_query(self, query: str) -> list[float]:
        return [1.0, 0.0]

    def search_by_embedding(
        self, query_embedding: list[float], top_k: int = 5
    ) -> list[Document]:
        return self._documents[:top_k]


class FakeChatClient:
    model = "qwen3:0.6b"

    def chat(self, messages: list[dict[str, str]]) -> ChatResult:
        return ChatResult(
            content="Answer [chunk-00001]",
            input_tokens=120,
            output_tokens=15,
        )


def make_document() -> Document:
    return Document(
        content="SEPA Instant maximum execution time is ten seconds.",
        metadata=ChunkMetadata(
            file_id=uuid.UUID("11111111-1111-1111-1111-111111111111"),
            chunk_id="chunk-00001",
            page=27,
            section_title="4.2.3 Maximum Execution Time",
        ),
        similarity=0.91,
    )


def test_qa_service_emits_rag_spans() -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test")
    service = QaService(
        vector_store=FakeVectorStore([make_document()]),
        chat_client=FakeChatClient(),
        tracer=tracer,
    )

    response = service.ask("What is the execution time?", top_k=5)
    provider.shutdown()

    assert response.answer == "Answer [chunk-00001]"
    spans = {span.name: span for span in exporter.get_finished_spans()}
    assert set(spans) == {"ask", "rag.embed", "rag.retrieve", "rag.generate"}

    ask_span = spans["ask"]
    assert ask_span.attributes["langfuse.trace.name"] == "ask"
    assert ask_span.attributes["langfuse.observation.type"] == "span"
    ask_input = json.loads(ask_span.attributes["langfuse.observation.input"])
    assert ask_input == {"question": "What is the execution time?", "top_k": 5}
    ask_output = json.loads(ask_span.attributes["langfuse.observation.output"])
    assert ask_output["answer"] == "Answer [chunk-00001]"

    for child_name in ("rag.embed", "rag.retrieve", "rag.generate"):
        child = spans[child_name]
        assert child.parent is not None
        assert child.parent.span_id == ask_span.context.span_id

    embed_span = spans["rag.embed"]
    assert embed_span.attributes["langfuse.observation.type"] == "embedding"
    assert (
        embed_span.attributes["langfuse.observation.model.name"]
        == "nomic-embed-text"
    )
    assert embed_span.attributes["langfuse.observation.input"] == (
        "What is the execution time?"
    )

    retrieve_span = spans["rag.retrieve"]
    assert retrieve_span.attributes["langfuse.observation.type"] == "retriever"
    retrieve_output = json.loads(
        retrieve_span.attributes["langfuse.observation.output"]
    )
    assert retrieve_output == [
        {
            "chunk_id": "chunk-00001",
            "page": 27,
            "section_title": "4.2.3 Maximum Execution Time",
            "similarity": 0.91,
        }
    ]

    generate_span = spans["rag.generate"]
    assert generate_span.attributes["langfuse.observation.type"] == "generation"
    assert generate_span.attributes["gen_ai.system"] == "ollama"
    assert generate_span.attributes["gen_ai.request.model"] == "qwen3:0.6b"
    assert generate_span.attributes["gen_ai.usage.input_tokens"] == 120
    assert generate_span.attributes["gen_ai.usage.output_tokens"] == 15
    assert generate_span.attributes["langfuse.observation.output"] == (
        "Answer [chunk-00001]"
    )
    prompt = json.loads(generate_span.attributes["langfuse.observation.input"])
    assert [message["role"] for message in prompt] == ["system", "user"]


def test_qa_service_without_documents_still_emits_embed_and_retrieve() -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    service = QaService(
        vector_store=FakeVectorStore([]),
        chat_client=FakeChatClient(),
        tracer=provider.get_tracer("test"),
    )

    service.ask("Something unrelated")
    provider.shutdown()

    names = {span.name for span in exporter.get_finished_spans()}
    assert names == {"ask", "rag.embed", "rag.retrieve"}


def test_tracing_is_disabled_by_default() -> None:
    settings = Settings()
    assert settings.langfuse_enabled is False
    assert is_tracing_enabled(settings) is False

    from fastapi import FastAPI

    app = FastAPI()
    assert configure_tracing(app, settings) is None


def test_langfuse_headers_and_json_attr() -> None:
    settings = Settings(
        langfuse_enabled=True,
        langfuse_secret_key="sk-lf-test",
        langfuse_project_id="my-project",
    )
    assert is_tracing_enabled(settings) is True
    assert langfuse_headers(settings) == {
        "Authorization": "Bearer sk-lf-test",
        "langfuse-project-id": "my-project",
        "x-langfuse-ingestion-version": "4",
    }
    assert json_attr({"a": 1}) == '{"a": 1}'
