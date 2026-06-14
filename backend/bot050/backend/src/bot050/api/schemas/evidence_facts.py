"""Evidence fact DTOs."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from bot050.persistence.models import Citation
from bot050.persistence.types import CreatedVia


class EvidenceFactRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    scene_id: str
    fact_type: str
    subject_label: str
    predicate: str | None = None
    object_text: str
    metric_key: str | None = None
    value: float | None = None
    value_text: str | None = None
    unit: str | None = None
    time_period: str | None = None
    geography: str | None = None
    material_type: str | None = None
    confidence: str
    description: str | None = None
    source_doc_ids: list[str]
    source_refs: list[str]
    linked_entity_ids: list[str]
    linked_relation_ids: list[str]
    linked_issue_ids: list[str]
    linked_solution_ids: list[str]
    created_via: CreatedVia
    attributes: dict[str, Any]
    tags: list[str]
    extra: dict[str, Any]
    citations: list[Citation] = Field(default_factory=list)
    schema_version: int
    created_at: datetime
    updated_at: datetime
