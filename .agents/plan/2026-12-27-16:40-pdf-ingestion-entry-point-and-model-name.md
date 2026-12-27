# Plan: PDF ingestion entry point, configurable token chunking, DRY/PROD modes, and `model_name` on `embedded_files`

## Goal & scope

In `rag-service-python`:

1. Add Alembic migration `0004_embedded_files_model_name` adding `model_name` to `public.embedded_files`, dropping the UNIQUE constraint on `file_name` and the old index on `content_sha256`, and creating a UNIQUE index on `(content_sha256, model_name)`.
2. Update `EmbeddedFile` and `EmbeddedFilesRepository` for `model_name` and conflict resolution on `(content_sha256, model_name)`.
3. Add PDF extraction and token chunking (`pypdf`, `tiktoken`) with configurable `--chunk-tokens` and `--chunk-overlap`.
4. Add CLI entry point `ingest-pdf` runnable via `uv run ingest-pdf` with `--mode=DRY` (`--skip`, `--show`) and `--mode=PROD`.
5. Add/update unit and integration tests and docs.

## Step 1: dependencies and scripts (`rag-service-python/pyproject.toml`)

Add `pypdf` and `tiktoken` to dependencies and:

```toml
[project.scripts]
ingest-pdf = "rag_service.ingest_cli:main"
```

Run `uv sync` in `rag-service-python/`.

## Step 2: migration `0004_embedded_files_model_name.py`

Create `rag-service-python/alembic/versions/0004_embedded_files_model_name.py`:

- `upgrade()`:
  - `ALTER TABLE public.embedded_files ADD COLUMN IF NOT EXISTS model_name text NOT NULL DEFAULT 'nomic-embed-text'`
  - `ALTER TABLE public.embedded_files ALTER COLUMN model_name DROP DEFAULT`
  - `ALTER TABLE public.embedded_files DROP CONSTRAINT IF EXISTS embedded_files_file_name_key`
  - `DROP INDEX IF EXISTS public.embedded_files_content_sha256_idx`
  - `CREATE UNIQUE INDEX IF NOT EXISTS embedded_files_content_sha256_model_name_uidx ON public.embedded_files (content_sha256, model_name)`
- `downgrade()` reverses the above.

Do not modify `0003_create_embedded_files.py`.

## Step 3: update `rag-service-python/src/rag_service/embedded_files.py`

- `EmbeddedFile` gets `model_name: str`.
- `find_by_file_name` returns `list[EmbeddedFile]`, selects `model_name`, orders by `stored_at, id`.
- `find_by_content_sha256` selects `model_name`.
- Add `find_by_content_sha256_and_model(content_sha256, model_name) -> EmbeddedFile | None`.
- `register_if_absent` takes required `model_name`, inserts it, `ON CONFLICT (content_sha256, model_name) DO NOTHING`, and on conflict selects by `(content_sha256, model_name)`.

## Step 4: create `rag-service-python/src/rag_service/chunking.py`

- `PageText(page_number, text)` (1-based).
- `TextChunk(index, chunk_id, content, page, token_count)`.
- `extract_pdf_pages(pdf_path)` using `pypdf.PdfReader`, skipping empty pages.
- `chunk_pages(pages, chunk_tokens=500, chunk_overlap=50, encoding_name="cl100k_base")` using `tiktoken`, joining pages with `\n\n`, tracking the page of each token, producing overlapping chunks (`step = chunk_tokens - chunk_overlap`), validating parameters.

## Step 5: create `rag-service-python/src/rag_service/ingest.py` and `ingest_cli.py`

- `ingest.py`:
  - `DRY_RUN_FILE_ID = UUID("00000000-0000-0000-0000-000000000000")`
  - `PreparedPdf(file_name, content_sha256, chunks)`.
  - `ProdIngestResult(embedded_file, created, chunks_stored)`.
  - `prepare_pdf(pdf_path, chunk_tokens, chunk_overlap, encoding_name)`.
  - `build_documents(chunks, file_id)`.
  - `ingest_pdf_prod(prepared, model_name, repository, vector_store, batch_size=32)`.
- `ingest_cli.py`:
  - argparse CLI `ingest-pdf` with `--file`, `--mode` (`DRY`/`PROD`, default `DRY`), `--chunk-tokens` (500), `--chunk-overlap` (50), `--skip` (0), `--show` (10), `--batch-size` (32), `--model` (default from settings).
  - DRY prints summary + selected chunk metadata/content without DB or Ollama.
  - PROD registers embedded file, embeds and stores chunks in batches; prints "Already ingested" if duplicate.

## Step 6: tests

- Update `tests/integration/test_migrations_integration.py` for `model_name` column and unique index.
- Update `tests/integration/test_embedded_files_integration.py` for `model_name` behavior.
- Add `tests/unit/test_chunking.py` (chunking + DRY CLI with no DB/Ollama).
- Add `tests/integration/test_ingest_integration.py` (PROD ingestion idempotency and re-embedding with a new model).

## Step 7: docs

Update `rag-service-python/AGENTS.md` with migration `0004` and `uv run ingest-pdf` usage.

## Verification

From `rag-service-python/`:

1. `uv sync`
2. `uv run pytest tests/unit`
3. `uv run pytest` (Docker required)
4. `uv run ingest-pdf --file=../corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf --mode=DRY --chunk-tokens=500 --chunk-overlap=50 --skip=100 --show=10`
5. With `docker compose up -d` and `uv run alembic upgrade head`: `uv run ingest-pdf --file=../corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf --mode=PROD --chunk-tokens=500 --chunk-overlap=50` (and rerun to confirm idempotent "Already ingested").
