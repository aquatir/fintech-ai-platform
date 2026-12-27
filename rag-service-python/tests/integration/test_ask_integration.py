from fastapi.testclient import TestClient

from rag_service.embedded_files import EmbeddedFilesRepository, compute_content_sha256
from rag_service.metadata import ChunkMetadata
from rag_service.vector_store import Document, PgVectorStore


def test_post_ask_returns_answer_with_citations(
    database_url: str,
    vector_store: PgVectorStore,
    api_client: TestClient,
) -> None:
    content = (
        "SEPA Instant target maximum execution time is five seconds. "
        "The hard deadline for an SCT Inst Transaction is ten seconds."
    )
    repository = EmbeddedFilesRepository(database_url)
    embedded_file, created = repository.register_if_absent(
        file_name="regulatory/ask-test-rulebook.txt",
        content_sha256=compute_content_sha256(content.encode("utf-8")),
        model_name="nomic-embed-text",
    )
    assert created is True

    document = Document(
        content=content,
        metadata=ChunkMetadata(
            file_id=embedded_file.id,
            chunk_id="chunk-ask-00001",
            page=27,
            section_title="4.2.3 Maximum Execution Time",
        ),
    )
    vector_store.add([document])

    response = api_client.post(
        "/ask",
        json={
            "question": (
                "What is the SEPA Instant target maximum execution time "
                "for an SCT Inst Transaction?"
            ),
            "top_k": 5,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["model"] == "deterministic-chat"
    assert "[chunk-ask-00001]" in body["answer"]
    citations = body["citations"]
    assert len(citations) >= 1
    matching = [
        citation
        for citation in citations
        if citation["chunk_id"] == "chunk-ask-00001"
    ]
    assert len(matching) == 1
    citation = matching[0]
    assert citation["file_id"] == str(embedded_file.id)
    assert citation["page"] == 27
    assert citation["section_title"] == "4.2.3 Maximum Execution Time"
    assert citation["similarity"] is not None
    assert citation["similarity"] > 0.0
    assert citation["excerpt"] == content[:240]
