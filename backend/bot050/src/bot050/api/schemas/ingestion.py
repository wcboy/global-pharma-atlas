"""IngestionJob DTOs."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003 — pydantic needs runtime access
from typing import Any

from pydantic import BaseModel, ConfigDict

from bot050.persistence.types import JobStatus, TriggerMode  # noqa: TC001 — Pydantic field type


class IngestionJobRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    document_id: str | None = None
    scene_id: str | None = None
    trigger_mode: TriggerMode
    status: JobStatus
    result: dict[str, Any] | None = None
    error: str | None = None
    llm_provider: str | None = None
    llm_token_in: int | None = None
    llm_token_out: int | None = None
    attributes: dict[str, Any]
    extra: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
