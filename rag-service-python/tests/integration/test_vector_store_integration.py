from rag_service.embedded_files import EmbeddedFilesRepository, compute_content_sha256
from rag_service.metadata import ChunkMetadata
from rag_service.vector_store import Document, PgVectorStore


def test_adds_document_and_finds_it_by_similarity(
    database_url: str, vector_store: PgVectorStore
) -> None:
    content = "pgvector stores embeddings for retrieval"
    embedded_files = EmbeddedFilesRepository(database_url)
    embedded_file, created = embedded_files.register_if_absent(
        file_name="regulatory/test-doc.txt",
        content_sha256=compute_content_sha256(content.encode("utf-8")),
        model_name="nomic-embed-text",
    )
    assert created is True

    metadata = ChunkMetadata(
        file_id=embedded_file.id,
        chunk_id="test-doc-c001",
        section_title="Retrieval",
        source_url="https://example.test/test-doc",
        page=3,
    )
    document = Document(content=content, metadata=metadata)

    vector_store.add([document])

    results = vector_store.similarity_search("pgvector embeddings", top_k=5)

    by_id = {result.id: result for result in results}
    assert document.id in by_id
    found = by_id[document.id]
    assert found.content == content
    assert found.metadata == metadata
    assert found.metadata.file_id == embedded_file.id
    assert found.metadata.page == 3
    assert found.similarity is not None
    assert found.similarity > 0.0
