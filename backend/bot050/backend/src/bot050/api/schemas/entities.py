"""Entity DTOs — request/response shapes for /api/entities."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from bot050.persistence.models import Citation
from bot050.persistence.types import CreatedVia, NodeKind


class EntityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    # NodeKind refactor — defaults to ACTOR so existing manual-create
    # callers don't have to know about kinds. The route layer enforces
    # the (kind, actor_type) combo invariant.
    node_kind: NodeKind = NodeKind.ACTOR
    actor_type: str
    description_short: str | None = None
    aliases: list[str] = Field(default_factory=list)
    created_via: CreatedVia = CreatedVia.MANUAL
    attributes: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)
    sub_entity_ids: list[str] = Field(default_factory=list)
    # Slice N — supplemental classifications. Primary stays in
    # `actor_type`; this list carries additional kinds (e.g. 患者组织
    # = primary association + secondary [patient]).
    secondary_actor_types: list[str] = Field(default_factory=list)

    @field_validator("label", mode="before")
    @classmethod
    def _strip_label(cls, v: object) -> str:
        if not isinstance(v, str):
            raise TypeError("label must be a string")
        s = v.strip()
        if not s:
            raise ValueError("label must not be empty")
        return s


class EntityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = None
    node_kind: NodeKind | None = None
    actor_type: str | None = None
    description_short: str | None = None
    aliases: list[str] | None = None
    attributes: dict[str, Any] | None = None
    tags: list[str] | None = None
    sub_entity_ids: list[str] | None = None
    secondary_actor_types: list[str] | None = None


class EntityRead(BaseModel):
    """Read DTO. Notably omits `embedding` (BLOB; D-phase only) and
    `deleted_at` (alive-only filter is enforced upstream)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    node_kind: NodeKind = NodeKind.ACTOR
    actor_type: str
    description_short: str | None = None
    aliases: list[str]
    source_refs: list[str]
    created_via: CreatedVia
    attributes: dict[str, Any]
    tags: list[str]
    extra: dict[str, Any]
    sub_entity_ids: list[str] = Field(default_factory=list)
    secondary_actor_types: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    # A3b — verification tri-tuple. (False, None, None) by default.
    verified: bool = False
    verified_by: str | None = None
    verified_at: datetime | None = None
    schema_version: int
    created_at: datetime
    updated_at: datetime


class EntityVerifyRequest(BaseModel):
    """Body for PATCH /api/entities/{id}/verify. verified=True signs off
    on the row (verified_by + verified_at filled server-side); False
    revokes (clears the reviewer + timestamp). The reviewer identity is
    server-side ("user" — until per-user auth lands), not client-supplied,
    so a frontend bug can't impersonate someone else."""

    model_config = ConfigDict(extra="forbid")

    verified: bool


class EntityReadDetail(EntityRead):
    narrative_count: int


class EntityBatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[EntityCreate]


class EntityBatchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[str]
