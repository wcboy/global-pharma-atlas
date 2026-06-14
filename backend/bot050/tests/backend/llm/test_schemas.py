"""Pydantic schema contract tests for LLM I/O.

Validates the contract documented in spec §3.1 — these schemas are the
boundary between the LLM and the alignment service (M5).
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from bot050.llm.schemas import (
    AlignmentHint,
    ExtractedEntity,
    ExtractedGroup,
    ExtractedRelation,
    ExtractionResult,
    SceneGenerationConstraints,
)
from bot050.persistence.types import ActorType, EdgeType, GroupSemanticType


def test_extracted_entity_round_trip() -> None:
    e = ExtractedEntity(
        label="商业保险公司",
        actor_type=ActorType.PAYER,
        description_short="承保健康险产品的金融机构",
        aliases=["商保公司"],
        attributes={"locale": "zh-CN"},
        alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
    )
    j = e.model_dump_json()
    assert ExtractedEntity.model_validate_json(j) == e


def test_extracted_entity_actor_type_enforced_to_known_values() -> None:
    """LLM must produce a known actor_type. Unknown → ValidationError;
    the post-processor (T6) is what falls back to OTHER, not the schema."""
    with pytest.raises(ValidationError):
        ExtractedEntity(
            label="X",
            actor_type="custom:not_a_real_type",  # type: ignore[arg-type]
            description_short="",
            alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
        )


def test_extracted_relation_default_direction_is_directed() -> None:
    r = ExtractedRelation(
        src_label="A",
        dst_label="B",
        label="付款",
        interaction_type=EdgeType.MONEY_FLOW,
        description_short="A 向 B 付款",
        description_detailed="详细描述。",
        alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
    )
    assert r.direction == "directed"


def test_alignment_hint_confidence_bounded() -> None:
    with pytest.raises(ValidationError):
        AlignmentHint(suggested_match_id=None, confidence=1.5, reasoning="")
    with pytest.raises(ValidationError):
        AlignmentHint(suggested_match_id=None, confidence=-0.1, reasoning="")


def test_extraction_result_empty_lists_default() -> None:
    r = ExtractionResult()
    assert r.entities == []
    assert r.relations == []
    assert r.groups == []
    assert r.chunk_meta == []
    assert r.raw_llm_responses == []


def test_extracted_group_member_labels_required() -> None:
    g = ExtractedGroup(
        label="支付链路",
        semantic_type=GroupSemanticType.PROCESS,
        member_labels=["A", "B"],
        description="x",
        alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
    )
    assert g.member_labels == ["A", "B"]


def test_scene_generation_constraints_defaults_match_spec() -> None:
    """Spec §3.8: min_entities=4, max_entities=15, min_relations=3, max_relations=25,
    require_groups=True."""
    c = SceneGenerationConstraints()
    assert c.min_entities == 4
    assert c.max_entities == 15
    assert c.min_relations == 3
    assert c.max_relations == 25
    assert c.require_groups is True


def test_scene_generation_constraints_max_must_be_ge_min() -> None:
    with pytest.raises(ValidationError):
        SceneGenerationConstraints(min_entities=10, max_entities=5)
