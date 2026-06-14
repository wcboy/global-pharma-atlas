"""Narrative DTOs."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from bot050.persistence.types import ParentType  # noqa: TC001 — Pydantic field type


class NarrativeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parent_type: ParentType
    parent_id: str
    scene_id: str | None = None
    text: str
    source_ref: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("text", mode="before")
    @classmethod
    def _non_empty(cls, v: object) -> str:
        if not isinstance(v, str):
            raise TypeError("text must be a string")
        if not v.strip():
            raise ValueError("text must not be empty")
        return v


class NarrativeRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    parent_type: ParentType
    parent_id: str
    scene_id: str | None = None
    text: str
    source_ref: str | None = None
    content_hash: str | None = None
    schema_version: int
    attributes: dict[str, Any]
    extra: dict[str, Any]
    extracted_at: datetime
