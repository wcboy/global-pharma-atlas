"""Relation DTOs."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from bot050.persistence.models import Citation
from bot050.persistence.types import CreatedVia, Direction, EdgeType


class RelationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    src_id: str
    dst_id: str
    scene_ids: list[str] = Field(default_factory=list)
    label: str
    interaction_type: EdgeType
    direction: Direction = Direction.DIRECTED
    description_short: str | None = None
    created_via: CreatedVia = CreatedVia.MANUAL
    attributes: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("label", mode="before")
    @classmethod
    def _strip_label(cls, v: object) -> str:
        if not isinstance(v, str):
            raise TypeError("label must be a string")
        s = v.strip()
        if not s:
            raise ValueError("label must not be empty")
        return s


class RelationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = None
    interaction_type: EdgeType | None = None
    description_short: str | None = None
    direction: Direction | None = None
    attributes: dict[str, Any] | None = None
    tags: list[str] | None = None


class RelationRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    src_id: str
    dst_id: str
    scene_ids: list[str]
    label: str
    interaction_type: EdgeType
    direction: Direction
    description_short: str | None = None
    source_refs: list[str]
    created_via: CreatedVia
    attributes: dict[str, Any]
    tags: list[str]
    extra: dict[str, Any]
    citations: list[Citation] = Field(default_factory=list)
    schema_version: int
    created_at: datetime
    updated_at: datetime


class RelationBatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RelationCreate]


class RelationBatchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[str]
