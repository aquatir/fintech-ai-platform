import argparse
import json
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

from rag_service.config import get_settings
from rag_service.embedded_files import EmbeddedFilesRepository
from rag_service.embeddings import OllamaEmbeddingClient
from rag_service.ingest import (
    DRY_RUN_FILE_ID,
    build_documents,
    ingest_pdf_prod,
    prepare_pdf,
)
from rag_service.vector_store import PgVectorStore


def _format_duration(seconds: float) -> str:
    total_seconds = max(int(round(seconds)), 0)
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


class ProgressPrinter:
    """Prints chunk ingestion progress at most every `interval` seconds."""

    def __init__(
        self,
        *,
        interval: float = 10.0,
        stream: TextIO | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if interval <= 0:
            raise ValueError("interval must be > 0")
        self._interval = interval
        self._stream = stream if stream is not None else sys.stdout
        self._clock = clock
        self._started_at: float | None = None
        self._last_printed_at: float | None = None

    def __call__(self, done: int, total: int) -> None:
        now = self._clock()
        if self._started_at is None:
            self._started_at = now
            self._last_printed_at = now
            self._print(done, total, now)
            return

        assert self._last_printed_at is not None
        if done < total and now - self._last_printed_at < self._interval:
            return
        self._last_printed_at = now
        self._print(done, total, now)

    def _print(self, done: int, total: int, now: float) -> None:
        assert self._started_at is not None
        elapsed = max(now - self._started_at, 0.0)
        percent = 100.0 if total == 0 else (done / total) * 100.0
        remaining = max(total - done, 0)
        if done > 0 and elapsed > 0:
            speed = done / elapsed
            eta = _format_duration(remaining / speed)
        else:
            speed = 0.0
            eta = "unknown"
        print(
            f"Progress: {done}/{total} chunks ({percent:.1f}%) | "
            f"remaining={remaining} | elapsed={_format_duration(elapsed)} | "
            f"speed={speed:.2f} chunks/s | eta={eta}",
            file=self._stream,
            flush=True,
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ingest-pdf",
        description="Read a PDF, split it into token chunks, and ingest into pgvector.",
    )
    parser.add_argument(
        "--file",
        required=True,
        type=Path,
        help="Path to the PDF file to ingest.",
    )
    parser.add_argument(
        "--mode",
        choices=["DRY", "PROD", "DELETE"],
        default="DRY",
        type=str.upper,
        help=(
            "DRY prints chunks without DB/Ollama writes; PROD writes to DB; "
            "DELETE removes the file's embedded_files row and vector chunks."
        ),
    )
    parser.add_argument(
        "--chunk-tokens",
        type=int,
        default=500,
        help="Maximum tokens per chunk (default: 500).",
    )
    parser.add_argument(
        "--chunk-overlap",
        type=int,
        default=50,
        help="Overlapping tokens between consecutive chunks (default: 50).",
    )
    parser.add_argument(
        "--skip",
        type=int,
        default=0,
        help="DRY mode only: number of initial chunks to skip (default: 0).",
    )
    parser.add_argument(
        "--show",
        type=int,
        default=10,
        help="DRY mode only: number of chunks to print after skipping (default: 10).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=8,
        help="PROD mode only: number of chunks per embedding batch (default: 8).",
    )
    parser.add_argument(
        "--progress-interval",
        type=float,
        default=10.0,
        help="PROD mode only: seconds between progress updates (default: 10).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help=(
            "Embedding model name override for PROD/DELETE "
            "(defaults to OLLAMA_EMBEDDING_MODEL)."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.skip < 0:
        parser.error("--skip must be >= 0")
    if args.show <= 0:
        parser.error("--show must be > 0")
    if args.chunk_tokens <= 0:
        parser.error("--chunk-tokens must be > 0")
    if args.chunk_overlap < 0 or args.chunk_overlap >= args.chunk_tokens:
        parser.error("--chunk-overlap must be >= 0 and < --chunk-tokens")
    if args.progress_interval <= 0:
        parser.error("--progress-interval must be > 0")

    settings = get_settings()
    model_name = args.model or settings.ollama_embedding_model

    if args.mode == "DELETE":
        repository = EmbeddedFilesRepository(settings.db_url)
        chunks_deleted, files_deleted = repository.delete_by_file_name_and_model(
            file_name=args.file.name,
            model_name=model_name,
        )
        print(
            f"Deleted: file_name={args.file.name} model_name={model_name} "
            f"embedded_files_deleted={files_deleted} "
            f"chunks_deleted={chunks_deleted}"
        )
        return 0

    prepared = prepare_pdf(
        args.file,
        chunk_tokens=args.chunk_tokens,
        chunk_overlap=args.chunk_overlap,
    )

    if args.mode == "DRY":
        total = len(prepared.chunks)
        selected_chunks = prepared.chunks[args.skip : args.skip + args.show]
        selected_docs = build_documents(selected_chunks, file_id=DRY_RUN_FILE_ID)

        print("Mode: DRY (no database or Ollama calls)")
        print(f"File: {args.file} (file_name={prepared.file_name})")
        print(f"SHA-256: {prepared.content_sha256}")
        print(f"Model: {model_name}")
        print(
            f"Chunking: chunk_tokens={args.chunk_tokens}, "
            f"chunk_overlap={args.chunk_overlap}"
        )
        print(
            f"Total chunks: {total} | Skipping: {args.skip} | "
            f"Showing: {len(selected_chunks)}"
        )

        for chunk, doc in zip(selected_chunks, selected_docs, strict=True):
            metadata_json = json.dumps(
                doc.metadata.model_dump(mode="json", exclude_none=True)
            )
            print("=" * 80)
            print(
                f"Chunk #{chunk.index} | id={chunk.chunk_id} | "
                f"page={chunk.page} | tokens={chunk.token_count}"
            )
            print(f"Metadata: {metadata_json}")
            print("-" * 80)
            print(chunk.content)
        return 0

    embedding_client = OllamaEmbeddingClient(
        base_url=settings.ollama_base_url,
        model=model_name,
        dimensions=settings.embedding_dimensions,
        timeout=settings.ollama_embedding_timeout,
    )
    try:
        repository = EmbeddedFilesRepository(settings.db_url)
        vector_store = PgVectorStore(settings.db_url, embedding_client)
        result = ingest_pdf_prod(
            prepared,
            model_name=model_name,
            repository=repository,
            vector_store=vector_store,
            batch_size=args.batch_size,
            progress=ProgressPrinter(interval=args.progress_interval),
        )
    finally:
        embedding_client.close()

    if not result.created:
        print(
            f"Already ingested: file_id={result.embedded_file.id} "
            f"file_name={result.embedded_file.file_name} "
            f"content_sha256={result.embedded_file.content_sha256} "
            f"model_name={result.embedded_file.model_name}"
        )
        return 0

    print(
        f"Ingested: file_id={result.embedded_file.id} "
        f"file_name={result.embedded_file.file_name} "
        f"content_sha256={result.embedded_file.content_sha256} "
        f"model_name={result.embedded_file.model_name} "
        f"chunks_stored={result.chunks_stored}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
