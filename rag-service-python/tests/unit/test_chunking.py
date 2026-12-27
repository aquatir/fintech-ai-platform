import pytest

from rag_service.chunking import Heading, PageText, chunk_pages
from rag_service.ingest_cli import main


def test_chunk_pages_produces_overlapping_chunks() -> None:
    text = "alpha beta gamma delta epsilon zeta eta theta iota kappa"
    chunks = chunk_pages(
        [PageText(page_number=1, text=text)],
        chunk_tokens=4,
        chunk_overlap=2,
    )

    # 10 tokens, window 4, step 2 -> starts 0, 2, 4, 6, 8
    assert [c.index for c in chunks] == [0, 1, 2, 3, 4]
    assert [c.chunk_id for c in chunks] == [
        "chunk-00000",
        "chunk-00001",
        "chunk-00002",
        "chunk-00003",
        "chunk-00004",
    ]
    assert chunks[0].content == "alpha beta gamma delta"
    assert chunks[1].content.startswith("gamma delta")
    assert chunks[1].token_count == 4
    assert chunks[-1].content.endswith("kappa")
    assert all(c.page == 1 for c in chunks)


def test_chunk_pages_tracks_starting_page() -> None:
    pages = [
        PageText(page_number=1, text="one two three"),
        PageText(page_number=2, text="four five six"),
    ]

    chunks = chunk_pages(pages, chunk_tokens=2, chunk_overlap=0)

    assert [c.page for c in chunks] == [1, 1, 2, 2]
    assert [c.content for c in chunks] == [
        "one two",
        "three",
        "four five",
        "six",
    ]


def test_chunk_pages_assigns_section_titles_from_headings() -> None:
    pages = [
        PageText(page_number=1, text="alpha beta gamma"),
        PageText(page_number=2, text="delta epsilon zeta"),
    ]
    headings = [Heading(title="delta epsilon zeta", page=2, level=1)]

    chunks = chunk_pages(pages, headings=headings, chunk_tokens=4, chunk_overlap=0)

    assert chunks[0].section_title is None
    assert chunks[1].section_title == "delta epsilon zeta"


def test_chunk_pages_rejects_invalid_parameters() -> None:
    pages = [PageText(page_number=1, text="some text")]

    with pytest.raises(ValueError):
        chunk_pages(pages, chunk_tokens=0, chunk_overlap=0)
    with pytest.raises(ValueError):
        chunk_pages(pages, chunk_tokens=10, chunk_overlap=-1)
    with pytest.raises(ValueError):
        chunk_pages(pages, chunk_tokens=10, chunk_overlap=10)


def test_dry_mode_prints_selected_chunks_without_db(
    tmp_path, monkeypatch, capsys
) -> None:
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"fake pdf bytes")

    from rag_service import ingest

    prepared = ingest.PreparedPdf(
        file_name="sample.pdf",
        content_sha256="0" * 64,
        chunks=[
            ingest.TextChunk(
                index=i,
                chunk_id=f"chunk-{i:05d}",
                content=f"chunk content {i}",
                page=1,
                token_count=3,
            )
            for i in range(5)
        ],
    )
    monkeypatch.setattr("rag_service.ingest_cli.prepare_pdf", lambda *a, **kw: prepared)

    exit_code = main(
        [
            f"--file={pdf_path}",
            "--mode=DRY",
            "--skip=1",
            "--show=2",
        ]
    )

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "Mode: DRY" in out
    assert "Total chunks: 5 | Skipping: 1 | Showing: 2" in out
    assert "Chunk #1" in out
    assert "Chunk #2" in out
    assert "Chunk #0" not in out
    assert "Chunk #3" not in out
    assert "chunk content 1" in out
    assert "chunk content 2" in out
    assert "00000000-0000-0000-0000-000000000000" in out
