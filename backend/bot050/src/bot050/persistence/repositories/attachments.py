"""AttachmentsRepo — chat-uploaded files; read on demand by the agent.

Files live on disk under <attachments_root>/scenes/<scene_id>/attachments/.
The repo only owns the row metadata; storage lifecycle (write/read/unlink
the bytes) is the route layer's responsibility because it has access to
the upload buffer.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.models import Attachment
from bot050.persistence.repositories.base import (
    NotFoundError,
    now,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb


class AttachmentsRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, att: Attachment) -> None:
        self.conn.execute(
            """
            INSERT INTO attachments(
              id, scene_id, filename, mime_type, size_bytes, sha256,
              storage_path, uploaded_at, deleted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                att.id,
                att.scene_id,
                att.filename,
                att.mime_type,
                att.size_bytes,
                att.sha256,
                att.storage_path,
                att.uploaded_at,
                att.deleted_at,
            ],
        )

    def get(self, attachment_id: str) -> Attachment:
        cur = self.conn.execute("SELECT * FROM attachments WHERE id = ?", [attachment_id])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"attachment {attachment_id!r} not found")
        return Attachment.model_validate(row_to_dict(cur, row, (), {}))

    def list_by_scene(self, scene_id: str) -> list[Attachment]:
        cur = self.conn.execute(
            "SELECT * FROM attachments "
            "WHERE scene_id = ? AND deleted_at IS NULL "
            "ORDER BY uploaded_at",
            [scene_id],
        )
        rows = cur.fetchall()
        return [Attachment.model_validate(row_to_dict(cur, r, (), {})) for r in rows]

    def soft_delete(self, attachment_id: str) -> None:
        self.conn.execute(
            "UPDATE attachments SET deleted_at = ? WHERE id = ?",
            [now(), attachment_id],
        )
