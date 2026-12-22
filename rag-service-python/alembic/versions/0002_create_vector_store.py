"""create vector_store table and HNSW index

Revision ID: 0002_create_vector_store
Revises: 0001_enable_pgvector
Create Date: 2026-12-22

"""
from collections.abc import Sequence

from alembic import op

revision: str = "0002_create_vector_store"
down_revision: str | Sequence[str] | None = "0001_enable_pgvector"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.vector_store (
            id uuid PRIMARY KEY,
            content text,
            metadata json,
            embedding vector(768)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS spring_ai_vector_index
            ON public.vector_store
            USING hnsw (embedding vector_cosine_ops)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS public.spring_ai_vector_index")
    op.execute("DROP TABLE IF EXISTS public.vector_store")
