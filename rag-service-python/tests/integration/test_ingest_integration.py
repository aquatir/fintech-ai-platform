from rag_service.embedded_files import EmbeddedFilesRepository, compute_content_sha256
from rag_service.ingest import (
    PreparedPdf,
    ingest_pdf_prod,
)
from rag_service.chunking import TextChunk
from rag_service.vector_store import PgVectorStore


def _prepared(content: bytes, chunks: int = 3) -> PreparedPdf:
    chunk_list = [
        TextChunk(
            index=i,
            chunk_id=f"chunk-{i:05d}",
            content=f"sepa instant rule chunk {i}",
            page=i + 1,
            token_count=4,
        )
        for i in range(chunks)
    ]
    return PreparedPdf(
        file_name="regulatory/test-rulebook.pdf",
        content_sha256=compute_content_sha256(content),
        chunks=chunk_list,
    )


def test_ingest_pdf_prod_stores_chunks_and_is_idempotent(
    database_url: str,
    vector_store: PgVectorStore,
) -> None:
    repository = EmbeddedFilesRepository(database_url)
    prepared = _prepared(b"rulebook prod content")

    first = ingest_pdf_prod(
        prepared,
        model_name="nomic-embed-text",
        repository=repository,
        vector_store=vector_store,
        batch_size=2,
    )

    assert first.created is True
    assert first.chunks_stored == 3
    assert first.embedded_file.model_name == "nomic-embed-text"

    second = ingest_pdf_prod(
        prepared,
        model_name="nomic-embed-text",
        repository=repository,
        vector_store=vector_store,
        batch_size=2,
    )

    assert second.created is False
    assert second.chunks_stored == 0
    assert second.embedded_file.id == first.embedded_file.id


def test_ingest_pdf_prod_reembeds_with_new_model(
    database_url: str,
    vector_store: PgVectorStore,
) -> None:
    repository = EmbeddedFilesRepository(database_url)
    prepared = _prepared(b"rulebook second model content")

    first = ingest_pdf_prod(
        prepared,
        model_name="nomic-embed-text",
        repository=repository,
        vector_store=vector_store,
    )
    second = ingest_pdf_prod(
        prepared,
        model_name="mxbai-embed-large",
        repository=repository,
        vector_store=vector_store,
    )

    assert first.created is True
    assert second.created is True
    assert second.chunks_stored == 3
    assert second.embedded_file.id != first.embedded_file.id
    assert second.embedded_file.model_name == "mxbai-embed-large"
