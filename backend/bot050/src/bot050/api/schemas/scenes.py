"""Scene API DTOs (separate from persistence model — drops `deleted_at`)."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from bot050.api.schemas.entities import EntityRead  # noqa: TC001
from bot050.api.schemas.groups import GroupRead  # noqa: TC001
from bot050.api.schemas.relations import RelationRead  # noqa: TC001


def _strip_required(name: str) -> Any:
    @field_validator(name, mode="before")  # type: ignore[misc]
    @classmethod
    def _v(cls: type[BaseModel], v: object) -> str:
        if not isinstance(v, str):
            raise TypeError(f"{name} must be a string")
        s = v.strip()
        if not s:
            raise ValueError(f"{name} must not be empty")
        return s

    return _v


def _strip_optional(name: str) -> Any:
    @field_validator(name, mode="before")  # type: ignore[misc]
    @classmethod
    def _v(cls: type[BaseModel], v: object) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise TypeError(f"{name} must be a string")
        s = v.strip()
        if not s:
            raise ValueError(f"{name} must not be empty")
        return s

    return _v


class SceneCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)

    _strip_name = _strip_required("name")


class SceneUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    description: str | None = None
    attributes: dict[str, Any] | None = None
    tags: list[str] | None = None

    _strip_name = _strip_optional("name")


class SceneRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    description: str | None = None
    attributes: dict[str, Any]
    tags: list[str]
    extra: dict[str, Any]
    schema_version: int
    created_at: datetime
    updated_at: datetime


class SceneWithCounts(SceneRead):
    entity_count: int
    relation_count: int


class SceneExport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene: SceneRead
    entities: list[EntityRead]
    relations: list[RelationRead]
    groups: list[GroupRead]
