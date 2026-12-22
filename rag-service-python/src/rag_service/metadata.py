from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ChunkMetadata(BaseModel):
    """Metadata stored for every vector_store row."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file_id: UUID
    chunk_id: str = Field(min_length=1)
    section_title: str | None = None
    source_url: str | None = None
    page: int | None = Field(default=None, ge=0)
