import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import tiktoken
from pypdf import PdfReader


@dataclass(frozen=True, kw_only=True)
class PageText:
    page_number: int  # 1-based PDF page number
    text: str


@dataclass(frozen=True, kw_only=True)
class Heading:
    title: str
    page: int  # 1-based PDF page number
    level: int


@dataclass(frozen=True, kw_only=True)
class TextChunk:
    index: int  # 0-based chunk index
    chunk_id: str
    content: str
    page: int  # 1-based page number where the chunk starts
    token_count: int
    section_title: str | None = None


def _collect_outline(reader: PdfReader) -> list[Heading]:
    """Collect headings from the PDF outline (bookmarks), ignoring file placeholders."""
    headings: list[Heading] = []

    def walk(items: list, level: int) -> None:
        for item in items:
            if isinstance(item, list):
                walk(item, level + 1)
                continue
            title = " ".join((getattr(item, "title", "") or "").split())
            if not title or title.lower().endswith(".pdf"):
                continue
            page_number = reader.get_destination_page_number(item) + 1
            if page_number < 1:
                continue
            headings.append(
                Heading(title=title, page=page_number, level=level)
            )

    walk(reader.outline, 0)
    return headings


def _extract_pages(reader: PdfReader) -> list[PageText]:
    pages: list[PageText] = []
    for page_index, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        cleaned = raw_text.strip()
        if cleaned:
            pages.append(PageText(page_number=page_index, text=cleaned))
    return pages


def extract_pdf_pages(pdf_path: Path) -> list[PageText]:
    """Extract text from each page of a PDF file using 1-based page numbers."""
    reader = PdfReader(str(pdf_path))
    return _extract_pages(reader)


def extract_pdf(pdf_path: Path) -> tuple[list[PageText], list[Heading]]:
    """Extract page texts and outline headings from a PDF file."""
    reader = PdfReader(str(pdf_path))
    return _extract_pages(reader), _collect_outline(reader)


def extract_pdf_headings(pdf_path: Path) -> list[Heading]:
    """Extract outline headings from a PDF file."""
    reader = PdfReader(str(pdf_path))
    return _collect_outline(reader)


def _heading_pattern(title: str) -> re.Pattern[str]:
    parts = [re.escape(part) for part in title.split()]
    return re.compile(
        r"(?im)^[ \t]*" + r"\s+".join(parts) + r"[ \t]*$"
    )


def chunk_pages(
    pages: list[PageText],
    *,
    headings: list[Heading] | None = None,
    chunk_tokens: int = 500,
    chunk_overlap: int = 50,
    encoding_name: str = "cl100k_base",
) -> list[TextChunk]:
    """Split extracted PDF pages into overlapping token chunks.

    Each chunk tracks the 1-based page number of its first token and the
    section_title active at its first token (derived from PDF outline headings).
    """
    if chunk_tokens <= 0:
        raise ValueError("chunk_tokens must be > 0")
    if chunk_overlap < 0:
        raise ValueError("chunk_overlap must be >= 0")
    if chunk_overlap >= chunk_tokens:
        raise ValueError("chunk_overlap must be smaller than chunk_tokens")

    encoding = tiktoken.get_encoding(encoding_name)

    headings_by_page: dict[int, list[Heading]] = defaultdict(list)
    for heading in headings or []:
        headings_by_page[heading.page].append(heading)

    all_tokens: list[int] = []
    token_pages: list[int] = []
    token_sections: list[str | None] = []
    active_section: str | None = None
    separator_tokens = encoding.encode("\n\n")

    for idx, page in enumerate(pages):
        if idx > 0 and all_tokens:
            all_tokens.extend(separator_tokens)
            token_pages.extend([page.page_number] * len(separator_tokens))
            token_sections.extend([active_section] * len(separator_tokens))
        page_tokens = encoding.encode(page.text)

        page_headings: list[tuple[int, str]] = []
        for heading in headings_by_page.get(page.page_number, []):
            match = _heading_pattern(heading.title).search(page.text)
            if match is None:
                continue
            token_offset = len(encoding.encode(page.text[: match.start()]))
            page_headings.append((token_offset, heading.title))
        page_headings.sort(key=lambda item: item[0])

        next_heading = 0
        for token_idx, token in enumerate(page_tokens):
            while (
                next_heading < len(page_headings)
                and page_headings[next_heading][0] <= token_idx
            ):
                active_section = page_headings[next_heading][1]
                next_heading += 1
            all_tokens.append(token)
            token_pages.append(page.page_number)
            token_sections.append(active_section)

    if not all_tokens:
        return []

    step = chunk_tokens - chunk_overlap
    chunks: list[TextChunk] = []
    start = 0
    chunk_index = 0

    while start < len(all_tokens):
        end = min(start + chunk_tokens, len(all_tokens))
        window_tokens = all_tokens[start:end]
        content = encoding.decode(window_tokens).strip()
        if content:
            chunks.append(
                TextChunk(
                    index=chunk_index,
                    chunk_id=f"chunk-{chunk_index:05d}",
                    content=content,
                    page=token_pages[start],
                    token_count=len(window_tokens),
                    section_title=token_sections[start],
                )
            )
            chunk_index += 1
        if end == len(all_tokens):
            break
        start += step

    return chunks
