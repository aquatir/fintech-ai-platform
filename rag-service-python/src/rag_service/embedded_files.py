import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime

import psycopg
from psycopg.rows import class_row


@dataclass(frozen=True, kw_only=True)
class EmbeddedFile:
    id: uuid.UUID
    file_name: str
    content_sha256: str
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

    def find_by_file_name(self, file_name: str) -> EmbeddedFile | None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, file_name, content_sha256, stored_at
                FROM public.embedded_files
                WHERE file_name = %s
                """,
                (file_name,),
            )
            return cur.fetchone()

    def find_by_content_sha256(self, content_sha256: str) -> list[EmbeddedFile]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, file_name, content_sha256, stored_at
                FROM public.embedded_files
                WHERE content_sha256 = %s
                ORDER BY stored_at, id
                """,
                (content_sha256,),
            )
            return cur.fetchall()

    def register_if_absent(
        self,
        *,
        file_name: str,
        content_sha256: str,
        file_id: uuid.UUID | None = None,
    ) -> tuple[EmbeddedFile, bool]:
        """Insert a file row unless file_name is already registered.

        Returns (embedded_file, created). If file_name already exists, returns the
        existing row with created=False; compare content_sha256 to detect that the
        file content changed since it was embedded.
        """
        new_id = file_id or uuid.uuid4()
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.embedded_files (id, file_name, content_sha256)
                VALUES (%s, %s, %s)
                ON CONFLICT (file_name) DO NOTHING
                RETURNING id, file_name, content_sha256, stored_at
                """,
                (new_id, file_name, content_sha256),
            )
            created = cur.fetchone()
            if created is not None:
                return created, True

            cur.execute(
                """
                SELECT id, file_name, content_sha256, stored_at
                FROM public.embedded_files
                WHERE file_name = %s
                """,
                (file_name,),
            )
            existing = cur.fetchone()
            if existing is None:
                raise RuntimeError(
                    f"Could not register or load embedded file '{file_name}'"
                )
            return existing, False
