import uuid
from dataclasses import dataclass, field
from typing import Protocol

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg.types.json import Json

from rag_service.embeddings import EmbeddingClient
from rag_service.metadata import ChunkMetadata


@dataclass(kw_only=True)
class Document:
    content: str
    metadata: ChunkMetadata
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    similarity: float | None = None


class Retriever(Protocol):
    def similarity_search(self, query: str, top_k: int = 5) -> list[Document]: ...


class PgVectorStore:
    """Explicit pgvector storage and cosine similarity search using psycopg."""

    def __init__(self, db_url: str, embedding_client: EmbeddingClient) -> None:
        self._db_url = db_url
        self._embedding_client = embedding_client

    def _connect(self) -> psycopg.Connection:
        conn = psycopg.connect(self._db_url, row_factory=dict_row)
        register_vector(conn)
        return conn

    def add(self, documents: list[Document]) -> list[uuid.UUID]:
        if not documents:
            return []

        embeddings = self._embedding_client.embed([doc.content for doc in documents])
        if len(embeddings) != len(documents):
            raise ValueError(
                f"Expected {len(documents)} embeddings, got {len(embeddings)}"
            )

        inserted_ids: list[uuid.UUID] = []
        with self._connect() as conn, conn.cursor() as cur:
            for doc, embedding in zip(documents, embeddings, strict=True):
                if len(embedding) != self._embedding_client.dimensions:
                    raise ValueError(
                        f"Expected embedding of {self._embedding_client.dimensions} "
                        f"dimensions, got {len(embedding)}"
                    )
                metadata_json = doc.metadata.model_dump(mode="json", exclude_none=True)
                cur.execute(
                    """
                    INSERT INTO public.vector_store (id, content, metadata, embedding)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (doc.id, doc.content, Json(metadata_json), embedding),
                )
                inserted_ids.append(doc.id)

        return inserted_ids

    @property
    def embedding_model(self) -> str | None:
        model = getattr(self._embedding_client, "model", None)
        return model if isinstance(model, str) else None

    def embed_query(self, query: str) -> list[float]:
        return self._embedding_client.embed_one(query)

    def similarity_search(self, query: str, top_k: int = 5) -> list[Document]:
        return self.search_by_embedding(self.embed_query(query), top_k=top_k)

    def search_by_embedding(
        self, query_embedding: list[float], top_k: int = 5
    ) -> list[Document]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, content, metadata,
                       1 - (embedding <=> %s::vector) AS similarity
                FROM public.vector_store
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (query_embedding, query_embedding, top_k),
            )
            rows = cur.fetchall()

        return [
            Document(
                id=row["id"],
                content=row["content"],
                metadata=ChunkMetadata.model_validate(row["metadata"] or {}),
                similarity=float(row["similarity"]),
            )
            for row in rows
        ]
