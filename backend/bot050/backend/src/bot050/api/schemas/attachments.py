"""Attachment DTOs.

Slice A scope: REST surface for chat-uploaded files. The agent's
read_attachment tool (Slice B) consumes the same rows but never returns
them through HTTP — it loads from disk via storage_path.
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003 — pydantic needs runtime access
from typing import Any

from pydantic import BaseModel, ConfigDict


class AttachmentRead(BaseModel):
    """REST shape for an attachment row.

    `storage_path` is intentionally omitted — clients should never
    reference the on-disk path directly; they hit
    GET /api/scenes/{id}/attachments/{aid} to download.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    scene_id: str
    filename: str
    mime_type: str | None = None
    size_bytes: int
    sha256: str
    uploaded_at: datetime


class AttachmentList(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AttachmentRead]
    total: int
    # Convenience for the chat panel's "Total file size" badge.
    total_bytes: int

    # Pydantic schemas with extra="forbid" + non-conflicting fields can
    # coexist with the generic ListResponse. Keeping a domain-specific
    # envelope so we can extend later (e.g. quota_used_bytes) without
    # rippling through the openapi-typescript codegen.
    @classmethod
    def from_rows(cls, rows: list[Any]) -> AttachmentList:
        # rows: Iterable[Attachment] (model). Build typed reads here so
        # the route stays declarative.
        items = [
            AttachmentRead(
                id=a.id,
                scene_id=a.scene_id,
                filename=a.filename,
                mime_type=a.mime_type,
                size_bytes=a.size_bytes,
                sha256=a.sha256,
                uploaded_at=a.uploaded_at,
            )
            for a in rows
        ]
        return cls(
            items=items,
            total=len(items),
            total_bytes=sum(a.size_bytes for a in rows),
        )
