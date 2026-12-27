# Plan: Add DELETE mode to ingest-pdf CLI

## Goal

Allow deleting a file's `embedded_files` row(s) and their `vector_store` chunks
from the console using the existing `ingest-pdf` entry point and `--file`
parameter, without running manual SQL in Docker.

## Steps

1. `embedded_files.py`: add `EmbeddedFilesRepository.delete_by_file_name_and_model(file_name, model_name) -> tuple[int, int]`
   that transactionally deletes all `vector_store` rows whose
   `metadata->>'file_id'` matches the file's ids and then deletes the
   `embedded_files` rows. Return `(chunks_deleted, files_deleted)`.
2. `ingest_cli.py`:
   - Add `DELETE` to `--mode` choices.
   - In `DELETE` mode, resolve `file_name = args.file.name`, model name from
     `--model` or `OLLAMA_EMBEDDING_MODEL`, call the repository delete method,
     print deleted counts, and exit 0. Skip PDF parsing in this mode.
   - Update help text for `--mode` and `--model`.
3. Tests:
   - Unit test CLI DELETE mode with a fake repository (verifies basename,
     model, printed counts, no PDF parsing).
   - Integration test repository delete removes chunks + embedded_files and
     returns counts; non-existent file returns `(0, 0)`.
4. Update `rag-service-python/AGENTS.md`.

## Verification

From `rag-service-python/`:
- `uv run pytest tests/unit`
- `uv run pytest`

Manual:
- `uv run ingest-pdf --file=../corpus/regulatory/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf --mode=DELETE`
  prints `Deleted: file_name=... model_name=nomic-embed-text embedded_files_deleted=... chunks_deleted=...`
