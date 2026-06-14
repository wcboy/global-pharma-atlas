"""Issue DTOs — request/response shapes for /api/issues."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from bot050.persistence.models import Citation
from bot050.persistence.types import CreatedVia, IssueStatus, Severity


class IssueCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: str
    label: str
    severity: Severity
    status: IssueStatus = IssueStatus.OPEN
    description: str | None = None
    anchored_entity_ids: list[str] = Field(default_factory=list)
    anchored_relation_ids: list[str] = Field(default_factory=list)
    source_doc_ids: list[str] = Field(default_factory=list)
    resolution_notes: str | None = None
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


class IssueUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = None
    severity: Severity | None = None
    status: IssueStatus | None = None
    description: str | None = None
    anchored_entity_ids: list[str] | None = None
    anchored_relation_ids: list[str] | None = None
    source_doc_ids: list[str] | None = None
    resolution_notes: str | None = None
    attributes: dict[str, Any] | None = None
    tags: list[str] | None = None


class SolutionRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    issue_id: str
    label: str
    description: str | None = None
    status: str = "proposed"
    source_doc_ids: list[str]
    source_refs: list[str]
    created_via: CreatedVia
    attributes: dict[str, Any]
    tags: list[str]
    extra: dict[str, Any]
    citations: list[Citation] = Field(default_factory=list)
    schema_version: int
    created_at: datetime
    updated_at: datetime


class IssueRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    scene_id: str
    label: str
    severity: Severity
    status: IssueStatus
    description: str | None = None
    anchored_entity_ids: list[str]
    anchored_relation_ids: list[str]
    source_doc_ids: list[str]
    resolution_notes: str | None = None
    source_refs: list[str]
    created_via: CreatedVia
    attributes: dict[str, Any]
    tags: list[str]
    extra: dict[str, Any]
    citations: list[Citation] = Field(default_factory=list)
    solutions: list[SolutionRead] = Field(default_factory=list)
    schema_version: int
    created_at: datetime
    updated_at: datetime
