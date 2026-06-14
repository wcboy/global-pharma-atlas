"""Group DTOs."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from bot050.persistence.types import CreatedVia, GroupSemanticType


class GroupCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    member_node_ids: list[str] = Field(default_factory=list)
    scene_ids: list[str] = Field(default_factory=list)
    description: str | None = None
    semantic_type: GroupSemanticType
    source_refs: list[str] = Field(default_factory=list)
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


class GroupUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = None
    description: str | None = None
    member_node_ids: list[str] | None = None
    semantic_type: GroupSemanticType | None = None
    attributes: dict[str, Any] | None = None
    tags: list[str] | None = None


class GroupRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    member_node_ids: list[str]
    scene_ids: list[str]
    description: str | None = None
    semantic_type: GroupSemanticType
    source_refs: list[str]
    created_via: CreatedVia
    attributes: dict[str, Any]
    tags: list[str]
    extra: dict[str, Any]
    schema_version: int
    created_at: datetime
    updated_at: datetime
