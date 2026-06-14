"""Pydantic schemas for the LLM I/O contract.

Per spec §3.1 — these schemas freeze the format the LLM produces and the
alignment service (M5) consumes. The post-processor (post_process.py)
narrows tolerable LLM noise (PBM, unknown actor_type) BEFORE these
schemas validate the result.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from bot050.persistence.types import (  # noqa: TC001 — Pydantic field type
    ActorType,
    EdgeType,
    GroupSemanticType,
    IssueStatus,
    Severity,
)


class AlignmentHint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suggested_match_id: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str


class ExtractedEntity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    actor_type: ActorType
    description_short: str
    aliases: list[str] = Field(default_factory=list)
    attributes: dict[str, object] = Field(default_factory=dict)
    alignment: AlignmentHint


class ExtractedRelation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    src_label: str
    dst_label: str
    label: str
    interaction_type: EdgeType
    direction: Literal["directed", "undirected"] = "directed"
    description_short: str
    description_detailed: str
    attributes: dict[str, object] = Field(default_factory=dict)
    alignment: AlignmentHint


class ExtractedGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    semantic_type: GroupSemanticType
    member_labels: list[str]
    description: str
    alignment: AlignmentHint


class ExtractedIssue(BaseModel):
    """Policy-implementation problem surfaced from the corpus.

    `anchored_entity_labels` and `anchored_relation_labels` reference labels
    from the same extraction (or existing entities). The alignment service
    later resolves them to actual db ids; unmatched references are dropped.
    Relation labels can be the bare relation label OR the disambiguated
    form `"src_label → dst_label | rel_label"` if the bare label is ambiguous.
    """

    model_config = ConfigDict(extra="forbid")

    label: str
    severity: Severity
    status: IssueStatus = IssueStatus.OPEN
    description: str
    anchored_entity_labels: list[str] = Field(default_factory=list)
    anchored_relation_labels: list[str] = Field(default_factory=list)
    resolution_notes: str | None = None


class ChunkMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_index: int
    char_offset_start: int
    char_offset_end: int
    entity_indices: list[int] = Field(default_factory=list)
    relation_indices: list[int] = Field(default_factory=list)


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entities: list[ExtractedEntity] = Field(default_factory=list)
    relations: list[ExtractedRelation] = Field(default_factory=list)
    groups: list[ExtractedGroup] = Field(default_factory=list)
    issues: list[ExtractedIssue] = Field(default_factory=list)
    chunk_meta: list[ChunkMeta] = Field(default_factory=list)
    raw_llm_responses: list[str] = Field(default_factory=list)


class SceneGenerationConstraints(BaseModel):
    """Bounds the LLM's output cardinality. Defaults from spec §3.8."""

    model_config = ConfigDict(extra="forbid")

    min_entities: int = 4
    max_entities: int = 15
    min_relations: int = 3
    max_relations: int = 25
    require_groups: bool = True

    @model_validator(mode="after")
    def _validate_bounds(self) -> SceneGenerationConstraints:
        if self.max_entities < self.min_entities:
            raise ValueError("max_entities must be >= min_entities")
        if self.max_relations < self.min_relations:
            raise ValueError("max_relations must be >= min_relations")
        return self
