"""DocumentsRepo — uploaded source files; text_extracted populated by ingestors."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import Document
from bot050.persistence.repositories.base import (
    NotFoundError,
    encode_json,
    now,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb

_JSON_FIELDS = ("attributes", "extra")
_JSON_DEFAULTS: dict[str, Any] = {"attributes": {}, "extra": {}}


class DocumentsRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, doc: Document) -> None:
        self.conn.execute(
            """
            INSERT INTO documents(
              id, filename, mime_type, ingestor_used, file_path,
              text_extracted, language, scene_id,
              schema_version, attributes, extra,
              uploaded_at, deleted_at,
              ocr_used, ocr_confidence
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?::JSON, ?::JSON, ?, ?, ?, ?)
            """,
            [
                doc.id,
                doc.filename,
                doc.mime_type,
                doc.ingestor_used,
                doc.file_path,
                doc.text_extracted,
                doc.language,
                doc.scene_id,
                doc.schema_version,
                encode_json(doc.attributes),
                encode_json(doc.extra),
                doc.uploaded_at,
                doc.deleted_at,
                doc.ocr_used,
                doc.ocr_confidence,
            ],
        )

    def get(self, doc_id: str) -> Document:
        cur = self.conn.execute("SELECT * FROM documents WHERE id = ?", [doc_id])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"document {doc_id!r} not found")
        return Document.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def list_by_scene(self, scene_id: str) -> list[Document]:
        cur = self.conn.execute(
            "SELECT * FROM documents WHERE scene_id = ? AND deleted_at IS NULL "
            "ORDER BY uploaded_at",
            [scene_id],
        )
        rows = cur.fetchall()
        return [
            Document.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS)) for r in rows
        ]

    def update_extracted(
        self,
        doc_id: str,
        *,
        text: str,
        language: str | None,
        ingestor_used: str,
        ocr_used: bool = False,
        ocr_confidence: float | None = None,
    ) -> None:
        self.conn.execute(
            """
            UPDATE documents
               SET text_extracted = ?,
                   language       = ?,
                   ingestor_used  = ?,
                   ocr_used       = ?,
                   ocr_confidence = ?
             WHERE id = ?
            """,
            [text, language, ingestor_used, ocr_used, ocr_confidence, doc_id],
        )

    def soft_delete(self, doc_id: str) -> None:
        self.conn.execute(
            "UPDATE documents SET deleted_at = ? WHERE id = ?",
            [now(), doc_id],
        )
