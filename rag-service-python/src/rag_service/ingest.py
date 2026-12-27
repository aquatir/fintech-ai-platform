import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from rag_service.chunking import TextChunk, chunk_pages, extract_pdf
from rag_service.embedded_files import (
    EmbeddedFile,
    EmbeddedFilesRepository,
    compute_content_sha256,
)
from rag_service.metadata import ChunkMetadata
from rag_service.vector_store import Document, PgVectorStore

DRY_RUN_FILE_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")

ProgressCallback = Callable[[int, int], None]


@dataclass(frozen=True, kw_only=True)
class PreparedPdf:
    file_name: str
    content_sha256: str
    chunks: list[TextChunk]


@dataclass(frozen=True, kw_only=True)
class ProdIngestResult:
    embedded_file: EmbeddedFile
    created: bool
    chunks_stored: int


def prepare_pdf(
    pdf_path: Path,
    *,
    chunk_tokens: int = 500,
    chunk_overlap: int = 50,
    encoding_name: str = "cl100k_base",
) -> PreparedPdf:
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    file_bytes = pdf_path.read_bytes()
    content_sha256 = compute_content_sha256(file_bytes)
    pages, headings = extract_pdf(pdf_path)
    chunks = chunk_pages(
        pages,
        headings=headings,
        chunk_tokens=chunk_tokens,
        chunk_overlap=chunk_overlap,
        encoding_name=encoding_name,
    )
    return PreparedPdf(
        file_name=pdf_path.name,
        content_sha256=content_sha256,
        chunks=chunks,
    )


def build_documents(chunks: list[TextChunk], *, file_id: uuid.UUID) -> list[Document]:
    return [
        Document(
            content=chunk.content,
            metadata=ChunkMetadata(
                file_id=file_id,
                chunk_id=chunk.chunk_id,
                page=chunk.page,
                section_title=chunk.section_title,
            ),
        )
        for chunk in chunks
    ]


def ingest_pdf_prod(
    prepared: PreparedPdf,
    *,
    model_name: str,
    repository: EmbeddedFilesRepository,
    vector_store: PgVectorStore,
    batch_size: int = 32,
    progress: ProgressCallback | None = None,
) -> ProdIngestResult:
    if batch_size <= 0:
        raise ValueError("batch_size must be > 0")

    embedded_file, created = repository.register_if_absent(
        file_name=prepared.file_name,
        content_sha256=prepared.content_sha256,
        model_name=model_name,
    )
    if not created:
        return ProdIngestResult(
            embedded_file=embedded_file,
            created=False,
            chunks_stored=0,
        )

    documents = build_documents(prepared.chunks, file_id=embedded_file.id)
    total = len(documents)
    if progress is not None:
        progress(0, total)

    stored = 0
    try:
        for start in range(0, total, batch_size):
            batch = documents[start : start + batch_size]
            vector_store.add(batch)
            stored += len(batch)
            if progress is not None:
                progress(stored, total)
    except Exception:
        repository.delete_by_file_name_and_model(
            file_name=prepared.file_name,
            model_name=model_name,
        )
        raise

    return ProdIngestResult(
        embedded_file=embedded_file,
        created=True,
        chunks_stored=stored,
    )
