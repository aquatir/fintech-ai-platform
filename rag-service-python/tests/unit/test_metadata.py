import uuid

import pytest
from pydantic import ValidationError

from rag_service.metadata import ChunkMetadata


def test_accepts_valid_metadata() -> None:
    file_id = uuid.uuid4()

    metadata = ChunkMetadata(
        file_id=file_id,
        chunk_id="chunk-1",
        section_title="SEPA Instant settlement",
        source_url="https://example.test/rulebook",
        page=12,
    )

    assert metadata.file_id == file_id
    assert metadata.chunk_id == "chunk-1"
    assert metadata.section_title == "SEPA Instant settlement"
    assert metadata.source_url == "https://example.test/rulebook"
    assert metadata.page == 12


def test_optional_fields_default_to_none() -> None:
    metadata = ChunkMetadata(file_id=uuid.uuid4(), chunk_id="chunk-1")

    assert metadata.section_title is None
    assert metadata.source_url is None
    assert metadata.page is None


def test_rejects_missing_required_fields() -> None:
    with pytest.raises(ValidationError):
        ChunkMetadata(file_id=uuid.uuid4())  # chunk_id missing

    with pytest.raises(ValidationError):
        ChunkMetadata(chunk_id="chunk-1")  # file_id missing


def test_rejects_unknown_keys() -> None:
    with pytest.raises(ValidationError):
        ChunkMetadata(file_id=uuid.uuid4(), chunk_id="chunk-1", source="test")


def test_rejects_wrong_value_types_and_constraints() -> None:
    with pytest.raises(ValidationError):
        ChunkMetadata(file_id="not-a-uuid", chunk_id="chunk-1")

    with pytest.raises(ValidationError):
        ChunkMetadata(file_id=uuid.uuid4(), chunk_id="")

    with pytest.raises(ValidationError):
        ChunkMetadata(file_id=uuid.uuid4(), chunk_id="chunk-1", page=-1)

    with pytest.raises(ValidationError):
        ChunkMetadata(file_id=uuid.uuid4(), chunk_id="chunk-1", page="not-a-number")


def test_json_roundtrip_preserves_types_and_omits_none_fields() -> None:
    file_id = uuid.uuid4()
    metadata = ChunkMetadata(
        file_id=file_id,
        chunk_id="chunk-1",
        section_title="SEPA Instant settlement",
        page=12,
    )

    raw = metadata.model_dump(mode="json", exclude_none=True)

    assert raw == {
        "file_id": str(file_id),
        "chunk_id": "chunk-1",
        "section_title": "SEPA Instant settlement",
        "page": 12,
    }

    restored = ChunkMetadata.model_validate(raw)

    assert restored == metadata
    assert restored.file_id == file_id
    assert restored.page == 12
