"""Tests for alignment summary + d1 auto-accept gating."""

from __future__ import annotations

from bot050.alignment.summary import compute_summary
from bot050.alignment.types import (
    AlignedEntity,
    AlignedRelation,
    AlignmentDecision,
    MatchKind,
)
from bot050.llm.schemas import AlignmentHint, ExtractedEntity, ExtractedRelation
from bot050.persistence.types import ActorType, EdgeType


def _ae(kind: MatchKind, confidence: float = 1.0) -> AlignedEntity:
    return AlignedEntity(
        extracted=ExtractedEntity(
            label="x",
            actor_type=ActorType.PATIENT,
            description_short="x",
            aliases=[],
            attributes={},
            alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
        ),
        decision=AlignmentDecision(
            match_kind=kind,
            matched_id="ent_x" if kind != MatchKind.NEW and kind != MatchKind.CONFLICT else None,
            confidence=confidence,
            reason="r",
        ),
    )


def _ar(kind: MatchKind, confidence: float = 1.0) -> AlignedRelation:
    return AlignedRelation(
        extracted=ExtractedRelation(
            src_label="A",
            dst_label="B",
            label="x",
            interaction_type=EdgeType.MONEY_FLOW,
            description_short="x",
            description_detailed="x",
            alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
        ),
        decision=AlignmentDecision(
            match_kind=kind,
            matched_id="rel_x" if kind == MatchKind.EXACT else None,
            confidence=confidence,
            reason="r",
        ),
    )


def test_summary_counts_correctly() -> None:
    entities = [_ae(MatchKind.EXACT), _ae(MatchKind.NEW), _ae(MatchKind.NEW)]
    relations = [_ar(MatchKind.NEW), _ar(MatchKind.EXACT)]

    s = compute_summary(entities, relations)

    assert s.total_entities == 3
    assert s.matched_entities == 1
    assert s.new_entities == 2
    assert s.conflict_entities == 0
    assert s.total_relations == 2
    assert s.matched_relations == 1
    assert s.new_relations == 1
    assert s.conflict_relations == 0


def test_can_auto_accept_all_exact_or_new_no_conflict() -> None:
    s = compute_summary([_ae(MatchKind.EXACT), _ae(MatchKind.NEW)], [_ar(MatchKind.NEW)])
    assert s.can_auto_accept is True


def test_can_auto_accept_alias_counts_as_high_confidence() -> None:
    s = compute_summary([_ae(MatchKind.ALIAS)], [_ar(MatchKind.EXACT)])
    assert s.can_auto_accept is True


def test_cannot_auto_accept_when_any_conflict() -> None:
    s = compute_summary([_ae(MatchKind.EXACT), _ae(MatchKind.CONFLICT)], [])
    assert s.can_auto_accept is False
    assert s.conflict_entities == 1


def test_cannot_auto_accept_when_relation_conflict() -> None:
    s = compute_summary([_ae(MatchKind.EXACT)], [_ar(MatchKind.CONFLICT)])
    assert s.can_auto_accept is False
    assert s.conflict_relations == 1


def test_cannot_auto_accept_when_fuzzy_below_strict_threshold() -> None:
    """spec §3.7: fuzzy must be ≥ 95 for auto-accept (stricter than S2's 92)."""
    s = compute_summary([_ae(MatchKind.FUZZY, confidence=0.93)], [_ar(MatchKind.NEW)])
    assert s.can_auto_accept is False


def test_can_auto_accept_when_fuzzy_at_or_above_strict_threshold() -> None:
    s = compute_summary([_ae(MatchKind.FUZZY, confidence=0.96)], [_ar(MatchKind.NEW)])
    assert s.can_auto_accept is True


def test_cannot_auto_accept_when_llm_suggested_present() -> None:
    """spec §3.7 doesn't list llm_suggested in the auto-accept condition."""
    s = compute_summary([_ae(MatchKind.LLM_SUGGESTED, confidence=0.9)], [])
    assert s.can_auto_accept is False
