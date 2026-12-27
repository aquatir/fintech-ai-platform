import psycopg
import pytest

from rag_service.embedded_files import EmbeddedFilesRepository, compute_content_sha256
from rag_service.metadata import ChunkMetadata
from rag_service.vector_store import Document, PgVectorStore

MODEL = "nomic-embed-text"


def test_register_if_absent_creates_row_and_is_idempotent(database_url: str) -> None:
    repository = EmbeddedFilesRepository(database_url)
    content_hash = compute_content_sha256(b"rulebook v1")
    file_name = "regulatory/rulebook.pdf"

    created_file, created = repository.register_if_absent(
        file_name=file_name,
        content_sha256=content_hash,
        model_name=MODEL,
    )

    assert created is True
    assert created_file.file_name == file_name
    assert created_file.content_sha256 == content_hash
    assert created_file.model_name == MODEL
    assert created_file.stored_at.tzinfo is not None
    assert repository.find_by_file_name(file_name) == [created_file]
    assert repository.find_by_content_sha256(content_hash) == [created_file]
    assert (
        repository.find_by_content_sha256_and_model(
            content_sha256=content_hash,
            model_name=MODEL,
        )
        == created_file
    )

    existing_file, created_again = repository.register_if_absent(
        file_name=file_name,
        content_sha256=content_hash,
        model_name=MODEL,
    )

    assert created_again is False
    assert existing_file == created_file


def test_same_content_with_new_model_creates_second_row(database_url: str) -> None:
    repository = EmbeddedFilesRepository(database_url)
    content_hash = compute_content_sha256(b"rulebook model variant")
    file_name = "regulatory/model-variant.pdf"

    first_file, created = repository.register_if_absent(
        file_name=file_name,
        content_sha256=content_hash,
        model_name="nomic-embed-text",
    )
    assert created is True

    second_file, created_again = repository.register_if_absent(
        file_name=file_name,
        content_sha256=content_hash,
        model_name="mxbai-embed-large",
    )

    assert created_again is True
    assert second_file.id != first_file.id
    assert second_file.model_name == "mxbai-embed-large"
    rows = repository.find_by_file_name(file_name)
    assert len(rows) == 2


def test_register_if_absent_returns_existing_row_when_content_changed(
    database_url: str,
) -> None:
    repository = EmbeddedFilesRepository(database_url)
    file_name = "regulatory/changing-rulebook.pdf"
    old_hash = compute_content_sha256(b"changing-rulebook v1")
    new_hash = compute_content_sha256(b"changing-rulebook v2")

    old_file, created = repository.register_if_absent(
        file_name=file_name,
        content_sha256=old_hash,
        model_name=MODEL,
    )
    assert created is True

    existing_file, created_again = repository.register_if_absent(
        file_name=file_name,
        content_sha256=new_hash,
        model_name=MODEL,
    )

    assert created_again is True
    assert existing_file.id != old_file.id
    assert existing_file.content_sha256 == new_hash


def test_delete_by_file_name_and_model_removes_file_and_chunks(
    database_url: str,
    vector_store: PgVectorStore,
) -> None:
    repository = EmbeddedFilesRepository(database_url)
    file_name = "regulatory/delete-me.pdf"
    keep_file_name = "regulatory/keep-me.pdf"
    model_name = MODEL

    delete_file, created = repository.register_if_absent(
        file_name=file_name,
        content_sha256=compute_content_sha256(b"delete-me content"),
        model_name=model_name,
    )
    assert created is True
    keep_file, created = repository.register_if_absent(
        file_name=keep_file_name,
        content_sha256=compute_content_sha256(b"keep-me content"),
        model_name=model_name,
    )
    assert created is True

    delete_document = Document(
        content="delete me chunk",
        metadata=ChunkMetadata(
            file_id=delete_file.id,
            chunk_id="chunk-delete-01",
        ),
    )
    keep_document = Document(
        content="keep me chunk",
        metadata=ChunkMetadata(
            file_id=keep_file.id,
            chunk_id="chunk-keep-01",
        ),
    )
    vector_store.add([delete_document, keep_document])

    chunks_deleted, files_deleted = repository.delete_by_file_name_and_model(
        file_name=file_name,
        model_name=model_name,
    )

    assert chunks_deleted == 1
    assert files_deleted == 1
    assert repository.find_by_file_name(file_name) == []

    with psycopg.connect(database_url) as conn:
        deleted_chunks = conn.execute(
            """
            SELECT count(*) FROM public.vector_store
            WHERE metadata->>'file_id' = %s
            """,
            (str(delete_file.id),),
        ).fetchone()
        kept_chunks = conn.execute(
            """
            SELECT count(*) FROM public.vector_store
            WHERE metadata->>'file_id' = %s
            """,
            (str(keep_file.id),),
        ).fetchone()
    assert deleted_chunks is not None
    assert deleted_chunks[0] == 0
    assert kept_chunks is not None
    assert kept_chunks[0] == 1

    assert repository.delete_by_file_name_and_model(
        file_name="regulatory/does-not-exist.pdf",
        model_name=model_name,
    ) == (0, 0)


def test_rejects_invalid_content_sha256(database_url: str) -> None:
    repository = EmbeddedFilesRepository(database_url)

    with pytest.raises(psycopg.errors.CheckViolation):
        repository.register_if_absent(
            file_name="regulatory/invalid-hash.pdf",
            content_sha256="not-a-sha256",
            model_name=MODEL,
        )
