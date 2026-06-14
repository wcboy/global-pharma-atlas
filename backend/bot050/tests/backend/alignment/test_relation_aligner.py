"""Tests for relation triple-equality alignment."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

from bot050.alignment.relation_aligner import RelationAligner
from bot050.alignment.types import AlignmentDecision, MatchKind
from bot050.llm.schemas import AlignmentHint, ExtractedRelation
from bot050.persistence.models import CreatedVia, Direction, Relation
from bot050.persistence.types import EdgeType


def _decision(matched_id: str | None, kind: MatchKind = MatchKind.EXACT) -> AlignmentDecision:
    return AlignmentDecision(
        match_kind=kind,
        matched_id=matched_id,
        confidence=1.0 if matched_id else 0.0,
        reason="x",
    )


def _existing_relation(
    *,
    rid: str,
    src_id: str,
    dst_id: str,
    interaction_type: EdgeType = EdgeType.MONEY_FLOW,
    direction: Direction = Direction.DIRECTED,
) -> Relation:
    now = datetime.now(UTC)
    return Relation(
        id=rid,
        src_id=src_id,
        dst_id=dst_id,
        scene_ids=[],
        label="x",
        interaction_type=interaction_type,
        direction=direction,
        description_short=None,
        created_via=CreatedVia.MANUAL,
        embedding=None,
        attributes={},
        tags=[],
        extra={},
        deleted_at=None,
        created_at=now,
        updated_at=now,
    )


def _extracted(
    *,
    src_label: str = "A",
    dst_label: str = "B",
    interaction_type: EdgeType = EdgeType.MONEY_FLOW,
    direction: Direction = Direction.DIRECTED,
) -> ExtractedRelation:
    return ExtractedRelation(
        src_label=src_label,
        dst_label=dst_label,
        label="缴纳",
        interaction_type=interaction_type,
        direction=direction,
        description_short="x",
        description_detailed="x",
        attributes={},
        alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
    )


def test_triple_match_returns_exact() -> None:
    repo = MagicMock()
    repo.find_triple_match.return_value = _existing_relation(
        rid="rel_1", src_id="ent_a", dst_id="ent_b"
    )
    aligner = RelationAligner(relations_repo=repo)

    decision = aligner.align(
        extracted=_extracted(),
        label_to_decision={
            "A": _decision("ent_a"),
            "B": _decision("ent_b"),
        },
    )

    assert decision.match_kind == MatchKind.EXACT
    assert decision.matched_id == "rel_1"
    repo.find_triple_match.assert_called_once_with("ent_a", "ent_b", EdgeType.MONEY_FLOW)


def test_triple_match_with_direction_conflict() -> None:
    repo = MagicMock()
    repo.find_triple_match.return_value = _existing_relation(
        rid="rel_1", src_id="ent_a", dst_id="ent_b", direction=Direction.UNDIRECTED
    )
    aligner = RelationAligner(relations_repo=repo)

    decision = aligner.align(
        extracted=_extracted(direction=Direction.DIRECTED),
        label_to_decision={
            "A": _decision("ent_a"),
            "B": _decision("ent_b"),
        },
    )

    assert decision.match_kind == MatchKind.CONFLICT
    assert decision.matched_id is None
    assert "direction" in decision.reason


def test_no_triple_match_returns_new() -> None:
    repo = MagicMock()
    repo.find_triple_match.return_value = None
    aligner = RelationAligner(relations_repo=repo)

    decision = aligner.align(
        extracted=_extracted(),
        label_to_decision={
            "A": _decision("ent_a"),
            "B": _decision("ent_b"),
        },
    )

    assert decision.match_kind == MatchKind.NEW


def test_endpoint_new_means_relation_new_skip_repo_call() -> None:
    """If either endpoint resolved to NEW, relation must be NEW (no triple lookup)."""
    repo = MagicMock()
    aligner = RelationAligner(relations_repo=repo)

    decision = aligner.align(
        extracted=_extracted(),
        label_to_decision={
            "A": _decision(matched_id=None, kind=MatchKind.NEW),
            "B": _decision("ent_b"),
        },
    )

    assert decision.match_kind == MatchKind.NEW
    repo.find_triple_match.assert_not_called()


def test_endpoint_conflict_blocks_relation_alignment() -> None:
    """If an endpoint is in CONFLICT, the relation can't be aligned either."""
    repo = MagicMock()
    aligner = RelationAligner(relations_repo=repo)

    decision = aligner.align(
        extracted=_extracted(),
        label_to_decision={
            "A": _decision(matched_id=None, kind=MatchKind.CONFLICT),
            "B": _decision("ent_b"),
        },
    )

    assert decision.match_kind == MatchKind.CONFLICT
    assert "endpoint" in decision.reason.lower()
    repo.find_triple_match.assert_not_called()


def test_unknown_endpoint_label_treated_as_new() -> None:
    """If the orchestrator's map doesn't include an endpoint label (defensive), treat as NEW."""
    repo = MagicMock()
    aligner = RelationAligner(relations_repo=repo)

    decision = aligner.align(
        extracted=_extracted(src_label="A", dst_label="MISSING_FROM_MAP"),
        label_to_decision={"A": _decision("ent_a")},
    )

    assert decision.match_kind == MatchKind.NEW
    repo.find_triple_match.assert_not_called()
