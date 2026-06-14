"""Tests for the three-stage entity aligner."""

from __future__ import annotations

from datetime import UTC, datetime

from bot050.alignment.entity_aligner import EntityAligner
from bot050.alignment.types import MatchKind
from bot050.llm.schemas import AlignmentHint, ExtractedEntity
from bot050.persistence.models import CreatedVia, Entity
from bot050.persistence.types import ActorType


def _entity(
    *,
    eid: str,
    label: str,
    actor_type: str = "patient",
    aliases: list[str] | None = None,
) -> Entity:
    now = datetime.now(UTC)
    return Entity(
        id=eid,
        label=label,
        actor_type=actor_type,
        description_short=None,
        aliases=aliases or [],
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
    label: str,
    actor_type: ActorType = ActorType.PATIENT,
    suggested: str | None = None,
    confidence: float = 0.0,
) -> ExtractedEntity:
    return ExtractedEntity(
        label=label,
        actor_type=actor_type,
        description_short="x",
        aliases=[],
        attributes={},
        alignment=AlignmentHint(suggested_match_id=suggested, confidence=confidence, reasoning=""),
    )


def test_s1_exact_label_match_case_insensitive() -> None:
    existing = [_entity(eid="ent_42", label="商业保险公司")]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(_extracted(label="商业保险公司"))

    assert decision.match_kind == MatchKind.EXACT
    assert decision.matched_id == "ent_42"
    assert decision.confidence == 1.0


def test_s1_alias_match() -> None:
    existing = [_entity(eid="ent_99", label="商业保险公司", aliases=["商保公司"])]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(_extracted(label="商保公司"))

    assert decision.match_kind == MatchKind.ALIAS
    assert decision.matched_id == "ent_99"


def test_s1_no_match_returns_new_when_pool_empty() -> None:
    aligner = EntityAligner(existing=[])

    decision = aligner.align(_extracted(label="新主体"))

    assert decision.match_kind == MatchKind.NEW
    assert decision.matched_id is None


def test_s2_fuzzy_above_threshold_with_matching_actor_type() -> None:
    # token_sort_ratio("中华人民共和国国家医疗保障局", "中华人民共和国国家医疗保障局总局") ≈ 93.33 ≥ 92
    existing = [
        _entity(
            eid="ent_1",
            label="中华人民共和国国家医疗保障局总局",
            actor_type="government",
        )
    ]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(
        _extracted(label="中华人民共和国国家医疗保障局", actor_type=ActorType.GOVERNMENT)
    )

    assert decision.match_kind == MatchKind.FUZZY
    assert decision.matched_id == "ent_1"
    assert decision.confidence >= 0.92


def test_s2_fuzzy_above_threshold_but_actor_type_mismatch_falls_through() -> None:
    # Same string similarity but actor_type differs → S2 must NOT fire
    existing = [
        _entity(
            eid="ent_1",
            label="中华人民共和国国家医疗保障局总局",
            actor_type="government",
        )
    ]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(
        _extracted(label="中华人民共和国国家医疗保障局", actor_type=ActorType.PATIENT)
    )

    assert decision.match_kind == MatchKind.NEW  # falls through


def test_s2_fuzzy_below_threshold_falls_through() -> None:
    existing = [_entity(eid="ent_1", label="医院 X", actor_type="provider")]
    aligner = EntityAligner(existing=existing)

    # "完全无关的名称" vs "医院 X" → ratio < 92
    decision = aligner.align(_extracted(label="完全无关的名称", actor_type=ActorType.PROVIDER))

    assert decision.match_kind == MatchKind.NEW


def test_s2_fuzzy_picks_best_among_multiple() -> None:
    existing = [
        _entity(eid="ent_low", label="医院 A", actor_type="provider"),
        _entity(
            eid="ent_high",
            label="中华人民共和国国家医疗保障局总局",
            actor_type="government",
        ),
    ]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(
        _extracted(label="中华人民共和国国家医疗保障局", actor_type=ActorType.GOVERNMENT)
    )

    assert decision.match_kind == MatchKind.FUZZY
    assert decision.matched_id == "ent_high"


def test_s3_llm_suggestion_validated_and_above_threshold() -> None:
    existing = [_entity(eid="ent_42", label="某主体A", actor_type="patient")]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(
        _extracted(label="完全不同的标签X", suggested="ent_42", confidence=0.85)
    )

    assert decision.match_kind == MatchKind.LLM_SUGGESTED
    assert decision.matched_id == "ent_42"
    assert decision.confidence == 0.85


def test_s3_llm_suggestion_below_threshold_falls_through() -> None:
    existing = [_entity(eid="ent_42", label="某主体A", actor_type="patient")]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(
        _extracted(label="完全不同的标签X", suggested="ent_42", confidence=0.5)
    )

    assert decision.match_kind == MatchKind.NEW


def test_s3_llm_suggestion_hallucinated_id_ignored() -> None:
    """If LLM returns a suggested_match_id that doesn't exist, ignore it."""
    existing = [_entity(eid="ent_42", label="某主体A", actor_type="patient")]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(
        _extracted(label="完全不同的标签X", suggested="ent_999", confidence=0.95)
    )

    assert decision.match_kind == MatchKind.NEW


def test_s1_wins_over_s3_even_when_s3_would_match() -> None:
    """Stages must be applied in order; S1 short-circuits before S3 is consulted."""
    existing = [
        _entity(eid="ent_42", label="某主体A", actor_type="patient"),
        _entity(eid="ent_99", label="完全不同的标签X", actor_type="patient"),
    ]
    aligner = EntityAligner(existing=existing)

    # S1 exact-matches "完全不同的标签X" on ent_99; S3 would have matched ent_42
    decision = aligner.align(
        _extracted(label="完全不同的标签X", suggested="ent_42", confidence=0.95)
    )

    assert decision.match_kind == MatchKind.EXACT
    assert decision.matched_id == "ent_99"


def test_conflict_when_s2_and_s3_disagree() -> None:
    """If S2 fuzzy matches ent_1 AND S3 LLM suggests ent_2 (different), report CONFLICT."""
    existing = [
        _entity(
            eid="ent_1",
            label="中华人民共和国国家医疗保障局总局",
            actor_type="government",
        ),
        _entity(eid="ent_2", label="医保管理委员会", actor_type="government"),
    ]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(
        _extracted(
            label="中华人民共和国国家医疗保障局",
            actor_type=ActorType.GOVERNMENT,
            suggested="ent_2",
            confidence=0.9,
        )
    )

    assert decision.match_kind == MatchKind.CONFLICT
    assert decision.matched_id is None  # caller must resolve
    assert "ent_1" in decision.reason
    assert "ent_2" in decision.reason


def test_no_conflict_when_s2_and_s3_agree_on_same_id() -> None:
    existing = [
        _entity(
            eid="ent_1",
            label="中华人民共和国国家医疗保障局总局",
            actor_type="government",
        )
    ]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(
        _extracted(
            label="中华人民共和国国家医疗保障局",
            actor_type=ActorType.GOVERNMENT,
            suggested="ent_1",
            confidence=0.9,
        )
    )

    # S2 fires first and wins (S3 agrees so no conflict)
    assert decision.match_kind == MatchKind.FUZZY
    assert decision.matched_id == "ent_1"


def test_no_conflict_when_s3_below_threshold() -> None:
    """If S3 confidence is below threshold, S3 doesn't 'count' as a hit."""
    existing = [
        _entity(
            eid="ent_1",
            label="中华人民共和国国家医疗保障局总局",
            actor_type="government",
        ),
        _entity(eid="ent_2", label="医保委", actor_type="government"),
    ]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(
        _extracted(
            label="中华人民共和国国家医疗保障局",
            actor_type=ActorType.GOVERNMENT,
            suggested="ent_2",
            confidence=0.4,  # below 0.75
        )
    )

    assert decision.match_kind == MatchKind.FUZZY
    assert decision.matched_id == "ent_1"


def test_no_conflict_when_s3_id_hallucinated() -> None:
    """If S3 suggests a non-existent id, hallucination guard treats S3 as no-match."""
    existing = [
        _entity(
            eid="ent_1",
            label="中华人民共和国国家医疗保障局总局",
            actor_type="government",
        )
    ]
    aligner = EntityAligner(existing=existing)

    decision = aligner.align(
        _extracted(
            label="中华人民共和国国家医疗保障局",
            actor_type=ActorType.GOVERNMENT,
            suggested="ent_HALLUCINATED",
            confidence=0.95,
        )
    )

    assert decision.match_kind == MatchKind.FUZZY
    assert decision.matched_id == "ent_1"
