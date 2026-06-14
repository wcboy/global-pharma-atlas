"""Phase 3b — two-stage prompt rendering tests.

Spec §6.4. The prompts share the existing _SCENE_INIT_SYSTEM
controlled-vocab preamble (PBM→TPA, ActorType enums, Severity enums) so
the same vocabulary the model sees in single-pass is also visible in
each stage. These tests pin that contract — if a future refactor accidentally
strips the controlled-vocab block, the test breaks loudly.
"""

from __future__ import annotations

from bot050.llm.prompts import (
    ENTITIES_ONLY_PROMPT,
    RELATIONS_GIVEN_ENTITIES_PROMPT,
)


def test_entities_only_prompt_contains_stage1_instruction() -> None:
    assert "entities only" in ENTITIES_ONLY_PROMPT.system or (
        "只抽取实体" in ENTITIES_ONLY_PROMPT.system
    )


def test_entities_only_prompt_inherits_controlled_vocab() -> None:
    """Inherits the actor-type vocabulary + PBM/TPA rule from doc-extract."""
    assert "actor_type" in ENTITIES_ONLY_PROMPT.system
    assert "PBM" in ENTITIES_ONLY_PROMPT.system  # the rejection rule mentions PBM
    assert "TPA" in ENTITIES_ONLY_PROMPT.system


def test_entities_only_render_user_substitutes_chunk() -> None:
    rendered = ENTITIES_ONLY_PROMPT.render_user(
        scene_name="测试场景",
        scene_description="描述",
        document_title="政策汇编",
        chunk_index=3,
        chunk_offset="120-240",
        existing_entity_labels=["A", "B"],
        chunk_text="片段文本。",
    )
    assert "测试场景" in rendered
    assert "政策汇编" in rendered
    assert "片段文本。" in rendered
    assert "chunk_index: 3" in rendered
    assert "- A" in rendered
    assert "- B" in rendered


def test_relations_given_entities_prompt_has_known_nodes_section() -> None:
    """The system prompt must mandate known_nodes-only references; the
    user template must have a {known_nodes_json} placeholder."""
    assert "known_nodes" in RELATIONS_GIVEN_ENTITIES_PROMPT.system
    assert "known_nodes_json" in RELATIONS_GIVEN_ENTITIES_PROMPT.user_template


def test_relations_given_entities_render_user_inserts_json() -> None:
    rendered = RELATIONS_GIVEN_ENTITIES_PROMPT.render_user(
        scene_name="商保",
        scene_description="商保创新药",
        document_title="通知",
        chunk_index=0,
        chunk_offset="0-100",
        existing_entity_labels=[],
        chunk_text="国家医保局组织。",
        known_nodes_json='[{"label": "国家医保局", "actor_type": "government", "aliases": []}]',
    )
    assert "国家医保局" in rendered
    # JSON block fences with the literal "json" tag
    assert '"label": "国家医保局"' in rendered


def test_relations_given_entities_inherits_controlled_vocab() -> None:
    """Same controlled vocab as stage 1, plus EdgeType / GroupSemanticType
    instructions for stage-2-specific output."""
    assert "interaction_type" in RELATIONS_GIVEN_ENTITIES_PROMPT.system
    assert "PBM" in RELATIONS_GIVEN_ENTITIES_PROMPT.system  # rejection rule
