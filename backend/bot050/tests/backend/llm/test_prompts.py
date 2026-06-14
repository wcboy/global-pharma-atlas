"""Prompt centralization — system, user template, few-shot examples.

Per spec §3.9: 2 scene-init few-shots (商保支付 simplified, 集采流程 simplified).
The MVP scope of M3 is scene-init only — doc-extract prompts land in M5.
"""

from __future__ import annotations

from bot050.llm.prompts import SCENE_INIT_PROMPT


def test_scene_init_system_mentions_actor_types_and_tpa_rule() -> None:
    sys_text = SCENE_INIT_PROMPT.system
    for token in (
        "government",
        "payer",
        "provider",
        "supplier",
        "patient",
        "intermediary",
        "media",  # Slice O — new vocab item
    ):
        assert token in sys_text, f"actor_type {token!r} missing from system prompt"
    assert "TPA" in sys_text
    assert "PBM" in sys_text  # explicitly forbidden


def test_scene_init_user_template_renders_with_inputs() -> None:
    rendered = SCENE_INIT_PROMPT.render_user(
        scene_name="商保支付",
        scene_description="探索国内商业健康保险的支付链路",
        existing_entity_labels=["国家医保局", "三甲医院"],
        constraints_summary="4-15 entities, 3-25 relations, groups required",
    )
    assert "商保支付" in rendered
    assert "国家医保局" in rendered
    assert "4-15 entities" in rendered


def test_scene_init_user_template_handles_empty_existing() -> None:
    rendered = SCENE_INIT_PROMPT.render_user(
        scene_name="X",
        scene_description="d",
        existing_entity_labels=[],
        constraints_summary="c",
    )
    assert "X" in rendered


def test_scene_init_has_two_few_shots() -> None:
    assert len(SCENE_INIT_PROMPT.examples) == 2
    labels = [ex.scene_name for ex in SCENE_INIT_PROMPT.examples]
    assert "商保支付" in labels
    assert "集采流程" in labels


def test_few_shot_outputs_are_valid_extraction_results() -> None:
    """Each few-shot's `output_json` must round-trip through ExtractionResult."""
    from bot050.llm.schemas import ExtractionResult

    for ex in SCENE_INIT_PROMPT.examples:
        ExtractionResult.model_validate_json(ex.output_json)
