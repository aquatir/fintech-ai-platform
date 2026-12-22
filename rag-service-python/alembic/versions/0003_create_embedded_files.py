"""create embedded_files table for ingestion bookkeeping

Revision ID: 0003_create_embedded_files
Revises: 0002_create_vector_store
Create Date: 2026-12-22

"""
from collections.abc import Sequence

from alembic import op

revision: str = "0003_create_embedded_files"
down_revision: str | Sequence[str] | None = "0002_create_vector_store"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.embedded_files (
            id uuid PRIMARY KEY,
            file_name text NOT NULL UNIQUE,
            content_sha256 text NOT NULL,
            stored_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT embedded_files_content_sha256_format_check
                CHECK (content_sha256 ~ '^[0-9a-f]{64}$')
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS embedded_files_content_sha256_idx
            ON public.embedded_files (content_sha256)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS public.embedded_files_content_sha256_idx")
    op.execute("DROP TABLE IF EXISTS public.embedded_files")
