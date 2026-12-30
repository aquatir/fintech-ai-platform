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
    TracedChatClient,
    TracedEmbeddingClient,
    TracedQaService,
    TracedVectorStore,
    configure_tracing,
    is_tracing_enabled,
    json_attr,
    langfuse_headers,
)
from rag_service.vector_store import Document


class FakeEmbeddingClient:
    model = "nomic-embed-text"
    dimensions = 2

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]

    def embed_one(self, text: str) -> list[float]:
        return [1.0, 0.0]


class FakeVectorStore:
    def __init__(
        self, documents: list[Document], embedding_client: FakeEmbeddingClient
    ) -> None:
        self._documents = documents
        self._embedding_client = embedding_client

    def similarity_search(self, query: str, top_k: int = 5) -> list[Document]:
        self._embedding_client.embed_one(query)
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


def build_traced_service(
    documents: list[Document],
) -> tuple[TracedQaService, TracerProvider, InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test")

    embedding_client = TracedEmbeddingClient(FakeEmbeddingClient(), tracer)
    vector_store = TracedVectorStore(
        FakeVectorStore(documents, embedding_client), tracer
    )
    chat_client = TracedChatClient(FakeChatClient(), tracer)
    service = TracedQaService(
        QaService(vector_store=vector_store, chat_client=chat_client),
        tracer,
    )
    return service, provider, exporter


def test_traced_qa_service_emits_rag_spans() -> None:
    service, provider, exporter = build_traced_service([make_document()])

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

    retrieve_span = spans["rag.retrieve"]
    assert retrieve_span.parent is not None
    assert retrieve_span.parent.span_id == ask_span.context.span_id

    embed_span = spans["rag.embed"]
    assert embed_span.parent is not None
    assert embed_span.parent.span_id == retrieve_span.context.span_id
    assert embed_span.attributes["langfuse.observation.type"] == "embedding"
    assert (
        embed_span.attributes["langfuse.observation.model.name"]
        == "nomic-embed-text"
    )
    assert embed_span.attributes["langfuse.observation.input"] == (
        "What is the execution time?"
    )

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
    assert generate_span.parent is not None
    assert generate_span.parent.span_id == ask_span.context.span_id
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


def test_traced_qa_service_without_documents_skips_generate() -> None:
    service, provider, exporter = build_traced_service([])

    response = service.ask("Something unrelated")
    provider.shutdown()

    assert response.citations == []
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
