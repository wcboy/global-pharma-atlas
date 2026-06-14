"""Document DTOs."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from bot050.api.schemas._types import UtcDatetime


class DocumentRead(BaseModel):
    """Public document DTO.

    `file_path` is intentionally absent — that's a server-internal
    absolute path leaking it would let clients enumerate the host
    filesystem layout (Sec-2). Frontend resolves a document by id and
    hits the download/read endpoints if it needs the bytes.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    filename: str
    mime_type: str | None = None
    ingestor_used: str | None = None
    text_extracted: str | None = None
    language: str | None = None
    scene_id: str | None = None
    schema_version: int
    attributes: dict[str, Any]
    extra: dict[str, Any]
    uploaded_at: UtcDatetime
