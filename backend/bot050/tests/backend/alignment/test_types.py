"""Schema sanity for alignment types."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from bot050.alignment.types import (
    AlignedEntity,
    AlignedExtractionResult,
    AlignedRelation,
    AlignmentDecision,
    AlignmentSummary,
    MatchKind,
)
from bot050.llm.schemas import (
    AlignmentHint,
    ExtractedEntity,
    ExtractedRelation,
    ExtractionResult,
)
from bot050.persistence.types import ActorType, EdgeType


def _make_extracted_entity(label: str = "投保用户") -> ExtractedEntity:
    return ExtractedEntity(
        label=label,
        actor_type=ActorType.PATIENT,
        description_short="x",
        aliases=[],
        attributes={},
        alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
    )


def _make_extracted_relation() -> ExtractedRelation:
    return ExtractedRelation(
        src_label="A",
        dst_label="B",
        label="x",
        interaction_type=EdgeType.MONEY_FLOW,
        description_short="x",
        description_detailed="x",
        alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
    )


def test_match_kind_enum_values() -> None:
    assert MatchKind.EXACT.value == "exact"
    assert MatchKind.ALIAS.value == "alias"
    assert MatchKind.FUZZY.value == "fuzzy"
    assert MatchKind.LLM_SUGGESTED.value == "llm_suggested"
    assert MatchKind.NEW.value == "new"
    assert MatchKind.CONFLICT.value == "conflict"


def test_alignment_decision_requires_match_kind() -> None:
    d = AlignmentDecision(match_kind=MatchKind.NEW, matched_id=None, confidence=0.0, reason="r")
    assert d.match_kind == MatchKind.NEW
    assert d.matched_id is None


def test_alignment_decision_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        AlignmentDecision.model_validate(
            {"match_kind": "new", "matched_id": None, "confidence": 0.0, "reason": "r", "extra": 1}
        )


def test_alignment_decision_confidence_bounded() -> None:
    with pytest.raises(ValidationError):
        AlignmentDecision(match_kind=MatchKind.NEW, matched_id=None, confidence=1.5, reason="r")
    with pytest.raises(ValidationError):
        AlignmentDecision(match_kind=MatchKind.NEW, matched_id=None, confidence=-0.1, reason="r")


def test_aligned_entity_wraps_extracted_and_decision() -> None:
    ae = AlignedEntity(
        extracted=_make_extracted_entity(),
        decision=AlignmentDecision(
            match_kind=MatchKind.NEW, matched_id=None, confidence=0.0, reason="r"
        ),
    )
    assert ae.extracted.label == "投保用户"
    assert ae.decision.match_kind == MatchKind.NEW


def test_aligned_relation_wraps_extracted_and_decision() -> None:
    ar = AlignedRelation(
        extracted=_make_extracted_relation(),
        decision=AlignmentDecision(
            match_kind=MatchKind.NEW, matched_id=None, confidence=0.0, reason="r"
        ),
    )
    assert ar.extracted.src_label == "A"


def test_alignment_summary_can_auto_accept_field() -> None:
    s = AlignmentSummary(
        total_entities=4,
        new_entities=4,
        matched_entities=0,
        conflict_entities=0,
        total_relations=3,
        new_relations=3,
        matched_relations=0,
        conflict_relations=0,
        can_auto_accept=True,
    )
    assert s.can_auto_accept is True


def test_aligned_extraction_result_round_trip() -> None:
    raw = ExtractionResult(entities=[], relations=[], groups=[])
    aer = AlignedExtractionResult(
        entities=[],
        relations=[],
        summary=AlignmentSummary(
            total_entities=0,
            new_entities=0,
            matched_entities=0,
            conflict_entities=0,
            total_relations=0,
            new_relations=0,
            matched_relations=0,
            conflict_relations=0,
            can_auto_accept=True,
        ),
        raw=raw,
    )
    dumped = aer.model_dump(mode="json")
    AlignedExtractionResult.model_validate(dumped)
