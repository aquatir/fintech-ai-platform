"""add model_name to embedded_files and replace unique index

Revision ID: 0004_embedded_files_model_name
Revises: 0003_create_embedded_files
Create Date: 2026-12-27

"""
from collections.abc import Sequence

from alembic import op

revision: str = "0004_embedded_files_model_name"
down_revision: str | Sequence[str] | None = "0003_create_embedded_files"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE public.embedded_files
            ADD COLUMN IF NOT EXISTS model_name text NOT NULL DEFAULT 'nomic-embed-text'
        """
    )
    op.execute(
        """
        ALTER TABLE public.embedded_files
            ALTER COLUMN model_name DROP DEFAULT
        """
    )
    op.execute(
        """
        ALTER TABLE public.embedded_files
            DROP CONSTRAINT IF EXISTS embedded_files_file_name_key
        """
    )
    op.execute("DROP INDEX IF EXISTS public.embedded_files_content_sha256_idx")
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS embedded_files_content_sha256_model_name_uidx
            ON public.embedded_files (content_sha256, model_name)
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP INDEX IF EXISTS public.embedded_files_content_sha256_model_name_uidx"
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS embedded_files_content_sha256_idx
            ON public.embedded_files (content_sha256)
        """
    )
    op.execute(
        """
        ALTER TABLE public.embedded_files
            ADD CONSTRAINT embedded_files_file_name_key UNIQUE (file_name)
        """
    )
    op.execute(
        """
        ALTER TABLE public.embedded_files
            DROP COLUMN IF EXISTS model_name
        """
    )
