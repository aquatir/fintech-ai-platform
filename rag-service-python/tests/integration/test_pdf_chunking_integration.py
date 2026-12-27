from pathlib import Path

import pytest

from rag_service.chunking import chunk_pages, extract_pdf

REPO_ROOT = Path(__file__).resolve().parents[3]
CORPUS_PDF = (
    REPO_ROOT
    / "corpus"
    / "regulatory"
    / "EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf"
)


@pytest.mark.skipif(not CORPUS_PDF.is_file(), reason="corpus PDF not present")
def test_extracts_headings_and_sections_from_rulebook_pdf() -> None:
    pages, headings = extract_pdf(CORPUS_PDF)

    assert len(pages) == 142
    assert len(headings) == 162
    titles = [heading.title for heading in headings]
    assert "0 DOCUMENT INFORMATION" in titles
    assert "4.5.2 DS-02 Inter-PSP Payment Dataset" in titles
    assert "ANNEX I SEPA INSTANT CREDIT TRANSFER ADHERENCE AGREEMENT" in titles
    assert not any(title.lower().endswith(".pdf") for title in titles)

    chunks = chunk_pages(
        pages,
        headings=headings,
        chunk_tokens=500,
        chunk_overlap=50,
    )

    sections = {chunk.section_title for chunk in chunks}
    assert "4.5.2 DS-02 Inter-PSP Payment Dataset" in sections
    assert "7 DEFINED TERMS IN THE RULEBOOK" in sections
    assert "ANNEX I SEPA INSTANT CREDIT TRANSFER ADHERENCE AGREEMENT" in sections

    ds02_chunk = next(
        chunk
        for chunk in chunks
        if chunk.section_title == "4.5.2 DS-02 Inter-PSP Payment Dataset"
    )
    assert ds02_chunk.page >= 51
