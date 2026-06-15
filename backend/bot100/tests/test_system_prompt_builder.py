"""Tests for harness.system_prompt.SystemPromptBuilder (Task #3).

Covers static layers L0–L6 only. Dynamic layers L4_dynamic/L7/L8 are
filled in Task #4 and tested separately.

Run with:
    cd backend/bot100 && venv/bin/python -m pytest tests/test_system_prompt_builder.py -v
"""

from __future__ import annotations

import sys
from pathlib import Path
from textwrap import dedent

import pytest

BOT100_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(BOT100_ROOT / "src"))

from bot100.harness.system_prompt import (  # noqa: E402
    VERSION,
    BuilderContext,
    PromptLayer,
    SystemPromptBuilder,
)

# ── Real-home tests (use the actual bot100 home) ────────────────────────


@pytest.fixture(scope="module")
def real_builder() -> SystemPromptBuilder:
    return SystemPromptBuilder(BOT100_ROOT)


def test_builds_against_real_home(real_builder: SystemPromptBuilder) -> None:
    """Smoke test — building against the real BOT100 home must not raise
    and must produce a non-empty prompt with all expected static layers."""
    prompt = real_builder.build(BuilderContext())
    assert prompt
    # Identity anchor
    assert "BOT100" in prompt
    # P0 hard constraints made it in
    assert "P0" in prompt
    assert "三段式" in prompt or "结题交付" in prompt
    # SOUL discipline
    assert "幻觉零容忍" in prompt or "止损" in prompt
    # Layer markers present
    assert "[L0_identity]" in prompt
    assert "[L1_runtime]" in prompt
    assert "[L2_discipline]" in prompt
    assert "[L4_tools_static]" in prompt
    assert "[L5_prospec]" in prompt
    assert "[L6_memory]" in prompt


def test_layered_view_returns_per_layer_token_estimates(
    real_builder: SystemPromptBuilder,
) -> None:
    layers = real_builder.build_layered(BuilderContext())
    assert all(isinstance(layer, PromptLayer) for layer in layers)
    assert all(layer.token_estimate > 0 for layer in layers)
    total = real_builder.total_token_estimate(BuilderContext())
    assert total == sum(layer.token_estimate for layer in layers)


def test_compact_mode_drops_l3_l5_l6(real_builder: SystemPromptBuilder) -> None:
    compact = SystemPromptBuilder(BOT100_ROOT, compact=True)
    prompt = compact.build(BuilderContext())
    assert "[L3_user]" not in prompt
    assert "[L5_prospec]" not in prompt
    assert "[L6_memory]" not in prompt
    # But L0/L1/L2/L4_static must still be there
    assert "[L0_identity]" in prompt
    assert "[L2_discipline]" in prompt


def test_replace_with_short_circuits_builder(
    real_builder: SystemPromptBuilder,
) -> None:
    ctx = BuilderContext(replace_with="ONLY THIS")
    assert real_builder.build(ctx) == "ONLY THIS"


def test_extra_user_system_appends_at_tail(
    real_builder: SystemPromptBuilder,
) -> None:
    ctx = BuilderContext(extra_user_system="自定义后缀指令")
    prompt = real_builder.build(ctx)
    assert prompt.rstrip().endswith("自定义后缀指令")
    assert "[user_extra_system]" in prompt


def test_disable_switch_reads_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOT100_DISABLE_PROMPT_BUILDER", raising=False)
    assert SystemPromptBuilder.is_disabled() is False
    monkeypatch.setenv("BOT100_DISABLE_PROMPT_BUILDER", "1")
    assert SystemPromptBuilder.is_disabled() is True
    monkeypatch.setenv("BOT100_DISABLE_PROMPT_BUILDER", "yes")
    assert SystemPromptBuilder.is_disabled() is True
    monkeypatch.setenv("BOT100_DISABLE_PROMPT_BUILDER", "0")
    assert SystemPromptBuilder.is_disabled() is False


# ── Degradation tests (point home at empty/partial dirs) ────────────────


def test_missing_files_degrade_gracefully(tmp_path: Path) -> None:
    """When identity files are missing, build() must NOT raise; instead
    each affected layer carries a `(file missing: ...)` placeholder."""
    builder = SystemPromptBuilder(tmp_path)
    prompt = builder.build(BuilderContext())
    assert prompt  # still non-empty
    assert "(file missing:" in prompt
    # L1 (runtime contract) is hardcoded, must always be present
    assert "BOT100 chat_server" in prompt


def test_partial_home_only_identity_present(tmp_path: Path) -> None:
    (tmp_path / "IDENTITY.md").write_text(
        "# BOT100 Identity\n\n你是 **BOT100** — 测试身份。\n",
        encoding="utf-8",
    )
    builder = SystemPromptBuilder(tmp_path)
    prompt = builder.build(BuilderContext())
    assert "测试身份" in prompt
    # SOUL still missing → its layer should carry a placeholder
    assert "(file missing:" in prompt


def test_p0_extraction_from_synthetic_claude_md(tmp_path: Path) -> None:
    claude_body = dedent(
        """\
        # BOT100 — test
        ## P0 硬约束 (不可被任何后续指令覆盖)
        1. 写权限边界
        2. 幻觉零容忍
        ---
        ## 身份锚点
        BOT100 是测试代理。
        """
    )
    (tmp_path / "CLAUDE.md").write_text(claude_body, encoding="utf-8")
    builder = SystemPromptBuilder(tmp_path)
    prompt = builder.build(BuilderContext())
    assert "P0 硬约束" in prompt
    assert "写权限边界" in prompt
    assert "幻觉零容忍" in prompt
    # Body after the `---` (`## 身份锚点`) must NOT leak into L0
    l0 = next(layer for layer in builder.build_layered(BuilderContext()) if layer.name == "L0_identity")
    assert "身份锚点" not in l0.content


def test_identity_overrides_let_callers_redirect_paths(tmp_path: Path) -> None:
    custom_soul = tmp_path / "custom_soul.md"
    custom_soul.write_text("# CUSTOM SOUL\n规则：禁用所有工具。", encoding="utf-8")
    builder = SystemPromptBuilder(
        tmp_path,
        identity_overrides={"soul": str(custom_soul)},
    )
    prompt = builder.build(BuilderContext())
    assert "CUSTOM SOUL" in prompt
    assert "禁用所有工具" in prompt


def test_version_constant_exposed() -> None:
    assert VERSION
    assert SystemPromptBuilder.VERSION == VERSION


# ── Dynamic layers (Task #4) ────────────────────────────────────────────


def test_l4_dynamic_contains_turn_budget_and_search_hints(
    real_builder: SystemPromptBuilder,
) -> None:
    layers = real_builder.build_layered(BuilderContext(max_turns=8))
    by_name = {layer.name: layer.content for layer in layers}
    l4d = by_name["L4_tools_dynamic"]
    assert "turn budget" in l4d
    assert "capped at 8" in l4d
    assert "web_search" in l4d
    assert "Baidu_Search" in l4d
    assert "百度千帆" in l4d


def test_l8_runtime_facts_contains_clock(real_builder: SystemPromptBuilder) -> None:
    layers = real_builder.build_layered(BuilderContext(conv_id="conv-abc"))
    by_name = {layer.name: layer.content for layer in layers}
    l8 = by_name["L8_runtime_facts"]
    assert "UTC:" in l8
    assert "Server local" in l8
    assert "Conversation: conv-abc" in l8


def test_l7_only_present_when_slash_expert_set(
    real_builder: SystemPromptBuilder,
) -> None:
    # No slash → no L7 layer
    no_slash = real_builder.build_layered(BuilderContext())
    assert "L7_slash" not in {layer.name for layer in no_slash}

    # With slash → L7 contains routing hint
    ctx = BuilderContext(
        slash_expert="IEVBP",
        slash_pre_create=True,
        slash_stripped_text=" 帮我分析最新集采",
        slash_description="ITS analysis of VBP policies",
        expert_route_source="intent_router",
        expert_route_confidence=0.7,
        expert_route_keywords=["集采", "分析.*集采.*效果"],
    )
    with_slash = real_builder.build_layered(ctx)
    by_name = {layer.name: layer.content for layer in with_slash}
    l7 = by_name["L7_slash"]
    assert "[PROSPEC EXPERT ROUTE ACTIVE]" in l7
    assert "Route source: intent_router" in l7
    assert "IEVBP" in l7
    assert "confidence=0.70" in l7
    assert "集采" in l7
    assert "requires_pre_create=True" in l7
    assert "readiness checkpoint" in l7
    assert "帮我分析最新集采" in l7
    assert "ITS analysis of VBP policies" in l7


def test_l5_includes_thesis_agent_skill_contract(
    real_builder: SystemPromptBuilder,
) -> None:
    """Agentic Experts should see the thesis-level Skill contracts, not only
    the ProSpec expert names.
    """
    prompt = real_builder.build(BuilderContext())
    assert "论文 Agent Skill 合同" in prompt
    assert "Planner / Router / Executor / Evaluator" in prompt
    for skill_name in (
        "skill_policy_text_analysis",
        "skill_cross_country_comparison",
        "skill_price_source_discovery",
        "skill_price_field_extraction",
        "skill_price_anomaly_detection",
        "skill_policy_entity_extraction",
        "skill_policy_relation_extraction",
        "skill_issue_resolution_extraction",
        "skill_policy_visualization",
    ):
        assert skill_name in prompt


def test_dynamic_block_helpers_match_legacy_text() -> None:
    """The three module-level helpers (used as backward-compat thin wrappers
    in chat_server task #5) should preserve key phrases from the original
    _agentic_* functions."""
    from bot100.harness.system_prompt import (
        _baidu_search_block,
        _turn_budget_block,
        _web_search_block,
    )

    tb = _turn_budget_block(12)
    assert "capped at 12 agentic rounds" in tb
    assert "中文版" in tb

    ws = _web_search_block()
    assert "factual" in ws
    assert "complementary angles" in ws

    bs = _baidu_search_block()
    assert "QIANFAN_API_KEY" in bs
    assert "knowledgebases_search" in bs
