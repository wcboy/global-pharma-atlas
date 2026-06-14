"""Integration tests for AlignmentService — the orchestrator over E + R aligners."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

from bot050.alignment.service import AlignmentService
from bot050.alignment.types import MatchKind
from bot050.llm.schemas import (
    AlignmentHint,
    ExtractedEntity,
    ExtractedRelation,
    ExtractionResult,
)
from bot050.persistence.models import CreatedVia, Entity
from bot050.persistence.types import ActorType, EdgeType


def _entity(eid: str, label: str, actor_type: str = "patient") -> Entity:
    now = datetime.now(UTC)
    return Entity(
        id=eid,
        label=label,
        actor_type=actor_type,
        description_short=None,
        aliases=[],
        created_via=CreatedVia.MANUAL,
        embedding=None,
        attributes={},
        tags=[],
        extra={},
        deleted_at=None,
        created_at=now,
        updated_at=now,
    )


def _ee(label: str, actor_type: ActorType = ActorType.PATIENT) -> ExtractedEntity:
    return ExtractedEntity(
        label=label,
        actor_type=actor_type,
        description_short="x",
        aliases=[],
        attributes={},
        alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
    )


def _er(src: str, dst: str) -> ExtractedRelation:
    return ExtractedRelation(
        src_label=src,
        dst_label=dst,
        label="x",
        interaction_type=EdgeType.MONEY_FLOW,
        description_short="x",
        description_detailed="x",
        alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
    )


def test_service_routes_each_entity_through_aligner_and_builds_label_map() -> None:
    existing = [_entity("ent_99", "商业保险公司")]
    relations_repo = MagicMock()
    relations_repo.find_triple_match.return_value = None

    service = AlignmentService(existing_entities=existing, relations_repo=relations_repo)
    result = ExtractionResult(
        entities=[_ee("商业保险公司"), _ee("新主体")],
        relations=[_er("商业保险公司", "新主体")],
        groups=[],
    )

    aligned = service.align(result)

    assert len(aligned.entities) == 2
    assert aligned.entities[0].decision.match_kind == MatchKind.EXACT
    assert aligned.entities[0].decision.matched_id == "ent_99"
    assert aligned.entities[1].decision.match_kind == MatchKind.NEW

    # Relation: src=ent_99 (matched), dst=new → relation must be NEW (no triple lookup)
    assert len(aligned.relations) == 1
    assert aligned.relations[0].decision.match_kind == MatchKind.NEW
    relations_repo.find_triple_match.assert_not_called()


def test_service_relation_with_both_endpoints_matched_does_triple_lookup() -> None:
    existing = [
        _entity("ent_a", "投保用户"),
        _entity("ent_b", "商业保险公司", actor_type="payer"),
    ]
    relations_repo = MagicMock()
    relations_repo.find_triple_match.return_value = None

    service = AlignmentService(existing_entities=existing, relations_repo=relations_repo)
    er = _er("投保用户", "商业保险公司")
    result = ExtractionResult(
        entities=[
            _ee("投保用户"),
            _ee("商业保险公司", actor_type=ActorType.PAYER),
        ],
        relations=[er],
        groups=[],
    )

    aligned = service.align(result)

    # Both endpoints matched → triple lookup happens
    assert all(e.decision.matched_id is not None for e in aligned.entities)
    relations_repo.find_triple_match.assert_called_once_with("ent_a", "ent_b", EdgeType.MONEY_FLOW)
    assert aligned.relations[0].decision.match_kind == MatchKind.NEW  # repo returned None


def test_service_summary_reflects_decisions() -> None:
    existing = [_entity("ent_99", "商业保险公司")]
    relations_repo = MagicMock()
    service = AlignmentService(existing_entities=existing, relations_repo=relations_repo)
    result = ExtractionResult(
        entities=[_ee("商业保险公司"), _ee("新主体")],
        relations=[],
        groups=[],
    )

    aligned = service.align(result)

    assert aligned.summary.total_entities == 2
    assert aligned.summary.matched_entities == 1
    assert aligned.summary.new_entities == 1
    assert aligned.summary.conflict_entities == 0
    assert aligned.summary.can_auto_accept is True


def test_service_preserves_raw_extraction_in_aligned_result() -> None:
    relations_repo = MagicMock()
    service = AlignmentService(existing_entities=[], relations_repo=relations_repo)
    raw = ExtractionResult(entities=[_ee("X")], relations=[], groups=[])

    aligned = service.align(raw)

    assert aligned.raw is raw  # identity-preserved (caller can re-use)


def test_scene_generate_response_round_trip_with_alignment() -> None:
    """SceneGenerateResponse must accept and round-trip an AlignedExtractionResult."""
    from bot050.alignment.types import (
        AlignedExtractionResult,
        AlignmentSummary,
    )
    from bot050.api.schemas.scenes_generate import SceneGenerateResponse
    from bot050.llm.schemas import ExtractionResult

    aligned = AlignedExtractionResult(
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
        raw=ExtractionResult(entities=[], relations=[], groups=[]),
    )

    resp = SceneGenerateResponse(
        scene_id="scene_x",
        job_id="job_x",
        extraction=aligned.raw,
        aligned=aligned,
    )
    dumped = resp.model_dump(mode="json")
    SceneGenerateResponse.model_validate(dumped)
    assert dumped["aligned"]["summary"]["can_auto_accept"] is True
