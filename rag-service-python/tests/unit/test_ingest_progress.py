import io
import uuid
from datetime import datetime, timezone

from rag_service.chunking import TextChunk
from rag_service.embedded_files import EmbeddedFile
from rag_service.ingest import PreparedPdf, ingest_pdf_prod
from rag_service.ingest_cli import ProgressPrinter, _format_duration


def test_format_duration() -> None:
    assert _format_duration(0) == "0s"
    assert _format_duration(9.6) == "10s"
    assert _format_duration(65) == "1m 05s"
    assert _format_duration(3661) == "1h 01m 01s"


def test_progress_printer_prints_initial_periodic_and_final_lines() -> None:
    stream = io.StringIO()
    ticks = iter([0.0, 5.0, 10.0, 15.0, 20.0])
    printer = ProgressPrinter(
        interval=10.0,
        stream=stream,
        clock=lambda: next(ticks),
    )

    printer(0, 100)  # initial line
    printer(10, 100)  # 5s since last print -> skipped
    printer(20, 100)  # 10s since last print -> printed
    printer(30, 100)  # 5s since last print -> skipped
    printer(100, 100)  # final line always printed

    lines = stream.getvalue().splitlines()
    assert len(lines) == 3
    assert lines[0].startswith(
        "Progress: 0/100 chunks (0.0%) | remaining=100 | elapsed=0s | "
        "speed=0.00 chunks/s | eta=unknown"
    )
    assert lines[1].startswith(
        "Progress: 20/100 chunks (20.0%) | remaining=80 | elapsed=10s | "
        "speed=2.00 chunks/s | eta=40s"
    )
    assert lines[2].startswith(
        "Progress: 100/100 chunks (100.0%) | remaining=0 | elapsed=20s | "
        "speed=5.00 chunks/s | eta=0s"
    )


def test_progress_printer_rejects_invalid_interval() -> None:
    try:
        ProgressPrinter(interval=0)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


class FakeRepository:
    def __init__(self) -> None:
        self._file = EmbeddedFile(
            id=uuid.UUID("22222222-2222-2222-2222-222222222222"),
            file_name="sample.pdf",
            content_sha256="a" * 64,
            model_name="nomic-embed-text",
            stored_at=datetime.now(timezone.utc),
        )
        self.deleted: list[tuple[str, str]] = []

    def register_if_absent(
        self,
        *,
        file_name: str,
        content_sha256: str,
        model_name: str,
        file_id: uuid.UUID | None = None,
    ) -> tuple[EmbeddedFile, bool]:
        return self._file, True

    def delete_by_file_name_and_model(
        self,
        *,
        file_name: str,
        model_name: str,
    ) -> tuple[int, int]:
        self.deleted.append((file_name, model_name))
        return 0, 1


class FakeVectorStore:
    def __init__(self) -> None:
        self.batches: list[int] = []

    def add(self, documents: list) -> list[uuid.UUID]:
        self.batches.append(len(documents))
        return [document.id for document in documents]


def test_ingest_pdf_prod_reports_progress_after_each_batch() -> None:
    prepared = PreparedPdf(
        file_name="sample.pdf",
        content_sha256="a" * 64,
        chunks=[
            TextChunk(
                index=i,
                chunk_id=f"chunk-{i:05d}",
                content=f"chunk content {i}",
                page=1,
                token_count=3,
            )
            for i in range(5)
        ],
    )
    vector_store = FakeVectorStore()
    events: list[tuple[int, int]] = []

    result = ingest_pdf_prod(
        prepared,
        model_name="nomic-embed-text",
        repository=FakeRepository(),  # type: ignore[arg-type]
        vector_store=vector_store,  # type: ignore[arg-type]
        batch_size=2,
        progress=lambda done, total: events.append((done, total)),
    )

    assert result.chunks_stored == 5
    assert vector_store.batches == [2, 2, 1]
    assert events == [(0, 5), (2, 5), (4, 5), (5, 5)]


class FailingVectorStore:
    def __init__(self) -> None:
        self.batches: list[int] = []

    def add(self, documents: list) -> list[uuid.UUID]:
        if self.batches:
            raise RuntimeError("embedding timed out")
        self.batches.append(len(documents))
        return [document.id for document in documents]


def test_ingest_pdf_prod_cleans_up_partial_data_on_failure() -> None:
    prepared = PreparedPdf(
        file_name="sample.pdf",
        content_sha256="a" * 64,
        chunks=[
            TextChunk(
                index=i,
                chunk_id=f"chunk-{i:05d}",
                content=f"chunk content {i}",
                page=1,
                token_count=3,
            )
            for i in range(3)
        ],
    )
    repository = FakeRepository()
    vector_store = FailingVectorStore()

    try:
        ingest_pdf_prod(
            prepared,
            model_name="nomic-embed-text",
            repository=repository,  # type: ignore[arg-type]
            vector_store=vector_store,  # type: ignore[arg-type]
            batch_size=2,
        )
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected RuntimeError")

    assert vector_store.batches == [2]
    assert repository.deleted == [("sample.pdf", "nomic-embed-text")]
