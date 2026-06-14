"""Alignment domain types — system-side decisions distinct from LLM-self-reported AlignmentHint.

`AlignmentHint` (in bot050.llm.schemas) is what the LLM thinks. `AlignmentDecision`
here is what the system *decides* after the three-stage pipeline. The two coexist:
the LLM hint feeds Stage 3, but the system decision is what ships in the response.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from bot050.llm.schemas import (  # noqa: TC001 — Pydantic field type
    ExtractedEntity,
    ExtractedIssue,
    ExtractedRelation,
    ExtractionResult,
)


class MatchKind(StrEnum):
    EXACT = "exact"
    ALIAS = "alias"
    FUZZY = "fuzzy"
    LLM_SUGGESTED = "llm_suggested"
    NEW = "new"
    CONFLICT = "conflict"


class AlignmentDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match_kind: MatchKind
    matched_id: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str


class AlignedEntity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extracted: ExtractedEntity
    decision: AlignmentDecision


class AlignedRelation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extracted: ExtractedRelation
    decision: AlignmentDecision


class AlignedIssue(BaseModel):
    """Issue with anchor labels resolved to db ids.

    Unlike entities/relations, issues are not deduplicated across runs —
    every extraction can yield a fresh issue row. So no AlignmentDecision
    is attached; only the resolved anchor ids the persistence layer needs.
    `unmatched_*_labels` records labels the LLM gave that we couldn't
    resolve, useful for telemetry / future fuzzy widening.
    """

    model_config = ConfigDict(extra="forbid")

    extracted: ExtractedIssue
    anchored_entity_ids: list[str]
    anchored_relation_ids: list[str]
    unmatched_entity_labels: list[str] = []
    unmatched_relation_labels: list[str] = []


class AlignmentSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_entities: int = Field(ge=0)
    new_entities: int = Field(ge=0)
    matched_entities: int = Field(ge=0)
    conflict_entities: int = Field(ge=0)
    total_relations: int = Field(ge=0)
    new_relations: int = Field(ge=0)
    matched_relations: int = Field(ge=0)
    conflict_relations: int = Field(ge=0)
    can_auto_accept: bool


class AlignedExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entities: list[AlignedEntity]
    relations: list[AlignedRelation]
    issues: list[AlignedIssue] = []
    summary: AlignmentSummary
    raw: ExtractionResult
