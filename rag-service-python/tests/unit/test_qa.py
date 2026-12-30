import json
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from rag_service.chat import ChatResult, OllamaChatClient
from rag_service.main import app, get_qa_service
from rag_service.metadata import ChunkMetadata
from rag_service.qa import (
    NO_CONTEXT_ANSWER,
    AskRequest,
    AskResponse,
    QaService,
    build_messages,
)
from rag_service.vector_store import Document


class FakeVectorStore:
    def __init__(self, documents: list[Document]) -> None:
        self._documents = documents
        self.embed_queries: list[str] = []
        self.search_calls: list[tuple[list[float], int]] = []

    def embed_query(self, query: str) -> list[float]:
        self.embed_queries.append(query)
        return [1.0, 0.0]

    def search_by_embedding(
        self, query_embedding: list[float], top_k: int = 5
    ) -> list[Document]:
        self.search_calls.append((query_embedding, top_k))
        return self._documents[:top_k]

    def similarity_search(self, query: str, top_k: int = 5) -> list[Document]:
        return self.search_by_embedding(self.embed_query(query), top_k=top_k)


class FakeChatClient:
    def __init__(
        self,
        response: str = "Answer [chunk-00001]",
        model: str = "fake-model",
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        self._response = response
        self._model = model
        self._input_tokens = input_tokens
        self._output_tokens = output_tokens
        self.calls: list[list[dict[str, str]]] = []

    @property
    def model(self) -> str:
        return self._model

    def chat(self, messages: list[dict[str, str]]) -> ChatResult:
        self.calls.append(messages)
        return ChatResult(
            content=self._response,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
        )


def make_document(
    *,
    content: str = "SEPA Instant target maximum execution time is five seconds.",
    chunk_id: str = "chunk-00001",
    page: int | None = 27,
    section_title: str | None = "4.2.3 Maximum Execution Time",
    similarity: float | None = 0.91,
) -> Document:
    return Document(
        content=content,
        metadata=ChunkMetadata(
            file_id=uuid.UUID("11111111-1111-1111-1111-111111111111"),
            chunk_id=chunk_id,
            page=page,
            section_title=section_title,
        ),
        similarity=similarity,
    )


def test_build_messages_includes_chunks_and_question() -> None:
    document = make_document()

    messages = build_messages("What is the execution time?", [document])

    assert messages[0]["role"] == "system"
    assert "chunk_id" in messages[0]["content"]
    user_content = messages[1]["content"]
    assert "Question: What is the execution time?" in user_content
    assert "[chunk-00001]" in user_content
    assert "page 27" in user_content
    assert "section: 4.2.3 Maximum Execution Time" in user_content
    assert document.content in user_content


def test_qa_service_returns_answer_and_citations() -> None:
    long_content = "x" * 300
    document = make_document(content=long_content)
    vector_store = FakeVectorStore([document])
    chat_client = FakeChatClient()
    service = QaService(vector_store=vector_store, chat_client=chat_client)

    response = service.ask("What is the execution time?", top_k=3)

    assert vector_store.embed_queries == ["What is the execution time?"]
    assert vector_store.search_calls == [([1.0, 0.0], 3)]
    assert len(chat_client.calls) == 1
    assert response.answer == "Answer [chunk-00001]"
    assert response.model == "fake-model"
    assert len(response.citations) == 1
    citation = response.citations[0]
    assert citation.chunk_id == "chunk-00001"
    assert str(citation.file_id) == "11111111-1111-1111-1111-111111111111"
    assert citation.page == 27
    assert citation.section_title == "4.2.3 Maximum Execution Time"
    assert citation.similarity == 0.91
    assert citation.excerpt == long_content[:240]


def test_qa_service_without_documents_skips_chat() -> None:
    vector_store = FakeVectorStore([])
    chat_client = FakeChatClient()
    service = QaService(vector_store=vector_store, chat_client=chat_client)

    response = service.ask("Something unrelated")

    assert response.answer == NO_CONTEXT_ANSWER
    assert response.citations == []
    assert response.model == "fake-model"
    assert chat_client.calls == []


def test_ask_request_validation() -> None:
    with pytest.raises(ValidationError):
        AskRequest(question="")
    with pytest.raises(ValidationError):
        AskRequest(question="   ")
    with pytest.raises(ValidationError):
        AskRequest(question="hi", top_k=0)
    with pytest.raises(ValidationError):
        AskRequest(question="hi", top_k=21)

    request = AskRequest(question="  hi  ", top_k=3)
    assert request.question == "hi"
    assert request.top_k == 3
    assert AskRequest(question="hi").top_k == 5


def test_ollama_chat_client_sends_expected_request_and_parses_answer() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"content": "ok"}})

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    chat_client = OllamaChatClient(
        base_url="http://ollama:11434/",
        model="qwen3:0.6b",
        client=http_client,
    )
    messages = [{"role": "user", "content": "hi"}]
    try:
        assert chat_client.model == "qwen3:0.6b"
        result = chat_client.chat(messages)
    finally:
        http_client.close()

    assert result.content == "ok"
    assert result.input_tokens is None
    assert result.output_tokens is None
    assert captured["url"] == "http://ollama:11434/api/chat"
    assert captured["payload"] == {
        "model": "qwen3:0.6b",
        "messages": messages,
        "stream": False,
        "think": False,
        "options": {
            "num_ctx": 4096,
            "num_predict": 512,
            "temperature": 0.0,
        },
    }


def test_ollama_chat_client_passes_options_and_parses_usage() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "message": {"content": "ok"},
                "prompt_eval_count": 123,
                "eval_count": 45,
            },
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    chat_client = OllamaChatClient(
        base_url="http://ollama:11434",
        model="qwen3:0.6b",
        num_ctx=2048,
        num_predict=128,
        temperature=0.2,
        client=http_client,
    )
    try:
        result = chat_client.chat([{"role": "user", "content": "hi"}])
    finally:
        http_client.close()

    assert result.content == "ok"
    assert result.input_tokens == 123
    assert result.output_tokens == 45
    assert captured["payload"]["options"] == {
        "num_ctx": 2048,
        "num_predict": 128,
        "temperature": 0.2,
    }


def test_ollama_chat_client_rejects_unexpected_payload() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": {}})

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    chat_client = OllamaChatClient(
        base_url="http://ollama:11434",
        model="qwen3:0.6b",
        client=http_client,
    )
    try:
        with pytest.raises(RuntimeError):
            chat_client.chat([{"role": "user", "content": "hi"}])
    finally:
        http_client.close()


class StubQaService:
    def __init__(self) -> None:
        self.calls: list[tuple[str, int | None]] = []

    def ask(self, question: str, top_k: int | None = None) -> AskResponse:
        self.calls.append((question, top_k))
        return AskResponse(
            answer="Stub answer [chunk-00001]",
            citations=[],
            model="stub-model",
        )


def test_health_endpoint_returns_ok() -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


class FailingQaService:
    def __init__(self, error: Exception) -> None:
        self._error = error

    def ask(self, question: str, top_k: int | None = None) -> AskResponse:
        raise self._error


def test_post_ask_maps_ollama_errors_to_http_responses() -> None:
    client = TestClient(app)
    try:
        request = httpx.Request("POST", "http://ollama:11434/api/chat")
        cases = [
            (httpx.ReadTimeout("timeout", request=request), 504),
            (
                httpx.HTTPStatusError(
                    "server error",
                    request=request,
                    response=httpx.Response(500, request=request),
                ),
                502,
            ),
            (httpx.ConnectError("unreachable", request=request), 503),
        ]
        def make_override(error: Exception):
            def override() -> FailingQaService:
                return FailingQaService(error)

            return override

        for error, expected_status in cases:
            app.dependency_overrides[get_qa_service] = make_override(error)
            response = client.post("/ask", json={"question": "What?"})
            assert response.status_code == expected_status
    finally:
        app.dependency_overrides.pop(get_qa_service, None)


def test_post_ask_endpoint_returns_response_and_validates_input() -> None:
    stub = StubQaService()
    app.dependency_overrides[get_qa_service] = lambda: stub
    client = TestClient(app)
    try:
        response = client.post(
            "/ask",
            json={"question": "What is the execution time?", "top_k": 3},
        )
        assert response.status_code == 200
        assert response.json() == {
            "answer": "Stub answer [chunk-00001]",
            "citations": [],
            "model": "stub-model",
        }
        assert stub.calls == [("What is the execution time?", 3)]

        assert (
            client.post("/ask", json={"question": ""}).status_code == 422
        )
        assert (
            client.post("/ask", json={"question": "hi", "top_k": 0}).status_code
            == 422
        )
    finally:
        app.dependency_overrides.pop(get_qa_service, None)
