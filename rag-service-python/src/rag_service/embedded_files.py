import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime

import psycopg
from psycopg.rows import class_row, tuple_row


@dataclass(frozen=True, kw_only=True)
class EmbeddedFile:
    id: uuid.UUID
    file_name: str
    content_sha256: str
    model_name: str
    stored_at: datetime


def compute_content_sha256(data: bytes) -> str:
    """Return the lowercase hex SHA-256 digest of file bytes."""
    return hashlib.sha256(data).hexdigest()


class EmbeddedFilesRepository:
    """Tracks which source files have been embedded (public.embedded_files)."""

    def __init__(self, db_url: str) -> None:
        self._db_url = db_url

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(self._db_url, row_factory=class_row(EmbeddedFile))

    def find_by_file_name(self, file_name: str) -> list[EmbeddedFile]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, file_name, content_sha256, model_name, stored_at
                FROM public.embedded_files
                WHERE file_name = %s
                ORDER BY stored_at, id
                """,
                (file_name,),
            )
            return cur.fetchall()

    def find_by_content_sha256(self, content_sha256: str) -> list[EmbeddedFile]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, file_name, content_sha256, model_name, stored_at
                FROM public.embedded_files
                WHERE content_sha256 = %s
                ORDER BY stored_at, id
                """,
                (content_sha256,),
            )
            return cur.fetchall()

    def find_by_content_sha256_and_model(
        self,
        *,
        content_sha256: str,
        model_name: str,
    ) -> EmbeddedFile | None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, file_name, content_sha256, model_name, stored_at
                FROM public.embedded_files
                WHERE content_sha256 = %s AND model_name = %s
                """,
                (content_sha256, model_name),
            )
            return cur.fetchone()

    def register_if_absent(
        self,
        *,
        file_name: str,
        content_sha256: str,
        model_name: str,
        file_id: uuid.UUID | None = None,
    ) -> tuple[EmbeddedFile, bool]:
        """Insert a file row unless (content_sha256, model_name) is already registered.

        Returns (embedded_file, created). If (content_sha256, model_name) already
        exists, returns the existing row with created=False.
        """
        new_id = file_id or uuid.uuid4()
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.embedded_files (id, file_name, content_sha256, model_name)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (content_sha256, model_name) DO NOTHING
                RETURNING id, file_name, content_sha256, model_name, stored_at
                """,
                (new_id, file_name, content_sha256, model_name),
            )
            created = cur.fetchone()
            if created is not None:
                return created, True

            cur.execute(
                """
                SELECT id, file_name, content_sha256, model_name, stored_at
                FROM public.embedded_files
                WHERE content_sha256 = %s AND model_name = %s
                """,
                (content_sha256, model_name),
            )
            existing = cur.fetchone()
            if existing is None:
                raise RuntimeError(
                    f"Could not register or load embedded file '{file_name}' "
                    f"for model '{model_name}'"
                )
            return existing, False

    def delete_by_file_name_and_model(
        self,
        *,
        file_name: str,
        model_name: str,
    ) -> tuple[int, int]:
        """Delete embedded_files rows for file_name/model and their vector chunks.

        Returns (chunks_deleted, files_deleted).
        """
        with psycopg.connect(self._db_url, row_factory=tuple_row) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id
                    FROM public.embedded_files
                    WHERE file_name = %s AND model_name = %s
                    """,
                    (file_name, model_name),
                )
                file_ids = [str(row[0]) for row in cur.fetchall()]
                if not file_ids:
                    return 0, 0

                cur.execute(
                    """
                    DELETE FROM public.vector_store
                    WHERE metadata->>'file_id' = ANY(%s)
                    """,
                    (file_ids,),
                )
                chunks_deleted = cur.rowcount
                cur.execute(
                    """
                    DELETE FROM public.embedded_files
                    WHERE file_name = %s AND model_name = %s
                    """,
                    (file_name, model_name),
                )
                files_deleted = cur.rowcount
        return chunks_deleted, files_deleted
