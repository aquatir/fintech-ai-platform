import hashlib
import math
import os
import re
import struct
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from testcontainers.community.postgres import PostgresContainer

from alembic import command
from rag_service.chat import ChatClient, ChatResult, OllamaChatClient
from rag_service.config import Settings
from rag_service.embeddings import EmbeddingClient, OllamaEmbeddingClient
from rag_service.main import app, get_qa_service
from rag_service.qa import QaService
from rag_service.vector_store import PgVectorStore

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class DeterministicEmbeddingClient:
    """Hashed bag-of-words embeddings for fast integration tests without Ollama."""

    def __init__(self, dimensions: int = 768) -> None:
        self._dimensions = dimensions

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector_for(text) for text in texts]

    def embed_one(self, text: str) -> list[float]:
        return self._vector_for(text)

    def _vector_for(self, text: str) -> list[float]:
        vector = [0.0] * self._dimensions
        if not text.strip():
            return vector

        for token in text.lower().split():
            cleaned = "".join(ch for ch in token if ch.isalnum())
            if not cleaned:
                continue
            digest = hashlib.sha256(cleaned.encode("utf-8")).digest()
            bucket = struct.unpack(">I", digest[:4])[0] % self._dimensions
            vector[bucket] += 1.0

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    with PostgresContainer("pgvector/pgvector:pg19", driver=None) as postgres:
        yield postgres


class DeterministicChatClient:
    """Deterministic chat client for fast integration tests without Ollama."""

    def __init__(self, model: str = "deterministic-chat") -> None:
        self._model = model

    @property
    def model(self) -> str:
        return self._model

    def chat(self, messages: list[dict[str, str]]) -> ChatResult:
        prompt = messages[-1]["content"] if messages else ""
        chunk_ids = list(
            dict.fromkeys(re.findall(r"\[(chunk-[0-9a-z-]+)\]", prompt))
        )
        if not chunk_ids:
            return ChatResult(content="Deterministic answer with no citations.")
        citations = ", ".join(f"[{chunk_id}]" for chunk_id in chunk_ids[:3])
        return ChatResult(
            content=f"Deterministic answer based on {citations}",
            input_tokens=len(prompt.split()),
            output_tokens=5,
        )


@pytest.fixture(scope="session")
def database_url(postgres_container: PostgresContainer) -> str:
    url = postgres_container.get_connection_url()
    alembic_config = Config(str(PROJECT_ROOT / "alembic.ini"))

    previous_db_url = os.environ.get("DB_URL")
    os.environ["DB_URL"] = url
    try:
        command.upgrade(alembic_config, "head")
    finally:
        if previous_db_url is None:
            os.environ.pop("DB_URL", None)
        else:
            os.environ["DB_URL"] = previous_db_url

    return url


@pytest.fixture(scope="session")
def embedding_client() -> Iterator[EmbeddingClient]:
    settings = Settings()
    use_ollama = os.getenv("TEST_OLLAMA", "false").lower() == "true"

    if use_ollama:
        client = OllamaEmbeddingClient(
            base_url=settings.ollama_base_url,
            model=settings.ollama_embedding_model,
            dimensions=settings.embedding_dimensions,
        )
        try:
            yield client
        finally:
            client.close()
    else:
        yield DeterministicEmbeddingClient(settings.embedding_dimensions)


@pytest.fixture(scope="session")
def chat_client() -> Iterator[ChatClient]:
    settings = Settings()
    use_ollama = os.getenv("TEST_OLLAMA", "false").lower() == "true"

    if use_ollama:
        client = OllamaChatClient(
            base_url=settings.ollama_base_url,
            model=settings.ollama_chat_model,
        )
        try:
            yield client
        finally:
            client.close()
    else:
        yield DeterministicChatClient()


@pytest.fixture(scope="session")
def vector_store(database_url: str, embedding_client: EmbeddingClient) -> PgVectorStore:
    return PgVectorStore(database_url, embedding_client)


@pytest.fixture(scope="session")
def qa_service(
    vector_store: PgVectorStore, chat_client: ChatClient
) -> QaService:
    return QaService(vector_store=vector_store, chat_client=chat_client)


@pytest.fixture(scope="session")
def api_client(qa_service: QaService) -> Iterator[TestClient]:
    app.dependency_overrides[get_qa_service] = lambda: qa_service
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_qa_service, None)
