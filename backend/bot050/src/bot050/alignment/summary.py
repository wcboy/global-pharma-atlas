"""Compute the alignment summary + d1 auto-accept gate.

Per spec §3.7, d1 auto-accept requires:
  ALL items satisfy:
    match_kind ∈ {exact, alias} OR
    (match_kind == fuzzy AND ratio ≥ 95) OR
    match_kind == new (no conflicts)
  AND no item is CONFLICT
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.alignment.types import (
    AlignedEntity,
    AlignedRelation,
    AlignmentDecision,
    AlignmentSummary,
    MatchKind,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

_AUTO_ACCEPT_FUZZY_THRESHOLD = 0.95  # spec §3.7 (stricter than S2's 0.92)


def _is_auto_acceptable(decision: AlignmentDecision) -> bool:
    if decision.match_kind in {MatchKind.EXACT, MatchKind.ALIAS, MatchKind.NEW}:
        return True
    if decision.match_kind == MatchKind.FUZZY:
        return decision.confidence >= _AUTO_ACCEPT_FUZZY_THRESHOLD
    # CONFLICT, LLM_SUGGESTED → user must review
    return False


def _count_kinds(decisions: Iterable[AlignmentDecision]) -> tuple[int, int, int]:
    """Returns (matched, new, conflict)."""
    materialized = list(decisions)
    matched = sum(
        1
        for d in materialized
        if d.match_kind
        in {MatchKind.EXACT, MatchKind.ALIAS, MatchKind.FUZZY, MatchKind.LLM_SUGGESTED}
    )
    new = sum(1 for d in materialized if d.match_kind == MatchKind.NEW)
    conflict = sum(1 for d in materialized if d.match_kind == MatchKind.CONFLICT)
    return matched, new, conflict


def compute_summary(
    entities: list[AlignedEntity],
    relations: list[AlignedRelation],
) -> AlignmentSummary:
    e_matched, e_new, e_conflict = _count_kinds(e.decision for e in entities)
    r_matched, r_new, r_conflict = _count_kinds(r.decision for r in relations)

    can_auto_accept = all(_is_auto_acceptable(e.decision) for e in entities) and all(
        _is_auto_acceptable(r.decision) for r in relations
    )

    return AlignmentSummary(
        total_entities=len(entities),
        new_entities=e_new,
        matched_entities=e_matched,
        conflict_entities=e_conflict,
        total_relations=len(relations),
        new_relations=r_new,
        matched_relations=r_matched,
        conflict_relations=r_conflict,
        can_auto_accept=can_auto_accept,
    )
