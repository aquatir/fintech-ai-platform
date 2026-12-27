from dataclasses import dataclass
from pathlib import Path

import tiktoken
from pypdf import PdfReader


@dataclass(frozen=True, kw_only=True)
class PageText:
    page_number: int  # 1-based PDF page number
    text: str


@dataclass(frozen=True, kw_only=True)
class TextChunk:
    index: int  # 0-based chunk index
    chunk_id: str
    content: str
    page: int  # 1-based page number where the chunk starts
    token_count: int


def extract_pdf_pages(pdf_path: Path) -> list[PageText]:
    """Extract text from each page of a PDF file using 1-based page numbers."""
    reader = PdfReader(str(pdf_path))
    pages: list[PageText] = []
    for page_index, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        cleaned = raw_text.strip()
        if cleaned:
            pages.append(PageText(page_number=page_index, text=cleaned))
    return pages


def chunk_pages(
    pages: list[PageText],
    *,
    chunk_tokens: int = 500,
    chunk_overlap: int = 50,
    encoding_name: str = "cl100k_base",
) -> list[TextChunk]:
    """Split extracted PDF pages into overlapping token chunks.

    Each chunk tracks the 1-based page number of its first token.
    """
    if chunk_tokens <= 0:
        raise ValueError("chunk_tokens must be > 0")
    if chunk_overlap < 0:
        raise ValueError("chunk_overlap must be >= 0")
    if chunk_overlap >= chunk_tokens:
        raise ValueError("chunk_overlap must be smaller than chunk_tokens")

    encoding = tiktoken.get_encoding(encoding_name)

    all_tokens: list[int] = []
    token_pages: list[int] = []
    separator_tokens = encoding.encode("\n\n")

    for idx, page in enumerate(pages):
        if idx > 0 and all_tokens:
            all_tokens.extend(separator_tokens)
            token_pages.extend([page.page_number] * len(separator_tokens))
        page_tokens = encoding.encode(page.text)
        all_tokens.extend(page_tokens)
        token_pages.extend([page.page_number] * len(page_tokens))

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
                )
            )
            chunk_index += 1
        if end == len(all_tokens):
            break
        start += step

    return chunks
