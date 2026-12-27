import psycopg
from psycopg.rows import tuple_row


def test_alembic_enables_pgvector_extension(database_url: str) -> None:
    with psycopg.connect(database_url, row_factory=tuple_row) as conn:
        installed = conn.execute(
            "SELECT count(*) FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()

    assert installed is not None
    assert installed[0] == 1


def test_alembic_creates_vector_store_table_with_expected_columns(database_url: str) -> None:
    with psycopg.connect(database_url, row_factory=tuple_row) as conn:
        embedding_type = conn.execute(
            """
            SELECT format_type(a.atttypid, a.atttypmod)
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public'
              AND c.relname = 'vector_store'
              AND a.attname = 'embedding'
              AND NOT a.attisdropped
            """
        ).fetchone()

        column_count = conn.execute(
            """
            SELECT count(*)
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'vector_store'
              AND column_name IN ('id', 'content', 'metadata', 'embedding')
            """
        ).fetchone()

    assert embedding_type is not None
    assert embedding_type[0] == "vector(768)"
    assert column_count is not None
    assert column_count[0] == 4


def test_alembic_creates_hnsw_index_on_vector_store(database_url: str) -> None:
    with psycopg.connect(database_url, row_factory=tuple_row) as conn:
        index_count = conn.execute(
            """
            SELECT count(*)
            FROM pg_indexes
            WHERE schemaname = 'public'
              AND tablename = 'vector_store'
              AND indexname = 'spring_ai_vector_index'
              AND indexdef ILIKE '%USING hnsw%'
            """
        ).fetchone()

    assert index_count is not None
    assert index_count[0] == 1


def test_alembic_creates_embedded_files_table_with_expected_columns(
    database_url: str,
) -> None:
    with psycopg.connect(database_url, row_factory=tuple_row) as conn:
        rows = conn.execute(
            """
            SELECT column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'embedded_files'
            """
        ).fetchall()

    column_types = dict(rows)
    assert column_types["id"] == "uuid"
    assert column_types["file_name"] == "text"
    assert column_types["content_sha256"] == "text"
    assert column_types["model_name"] == "text"
    assert column_types["stored_at"] == "timestamp with time zone"


def test_alembic_has_unique_content_model_index(database_url: str) -> None:
    with psycopg.connect(database_url, row_factory=tuple_row) as conn:
        new_index = conn.execute(
            """
            SELECT indexdef
            FROM pg_indexes
            WHERE schemaname = 'public'
              AND tablename = 'embedded_files'
              AND indexname = 'embedded_files_content_sha256_model_name_uidx'
            """
        ).fetchone()
        old_index = conn.execute(
            """
            SELECT count(*)
            FROM pg_indexes
            WHERE schemaname = 'public'
              AND tablename = 'embedded_files'
              AND indexname = 'embedded_files_content_sha256_idx'
            """
        ).fetchone()

    assert new_index is not None
    assert "UNIQUE" in new_index[0].upper()
    assert old_index is not None
    assert old_index[0] == 0
