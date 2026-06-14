"""REST schemas for scene_memory — Phase C Slice C.5."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003  # pydantic needs runtime access
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from bot050.persistence.models import (
    SceneMemory,  # noqa: TC001  # used in classmethod return type at runtime
)


class SceneMemoryRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    scope: str
    scene_id: str | None
    kind: str
    text: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_row(cls, row: SceneMemory) -> SceneMemoryRead:
        return cls(
            id=row.id,
            scope=row.scope,
            scene_id=row.scene_id,
            kind=row.kind,
            text=row.text,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


class SceneMemoryList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SceneMemoryRead]
    total: int

    @classmethod
    def from_rows(cls, rows: list[SceneMemory]) -> SceneMemoryList:
        items = [SceneMemoryRead.from_row(r) for r in rows]
        return cls(items=items, total=len(items))


class SceneMemoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=2000)
    kind: Literal["rule", "glossary", "fact"] = "rule"
