"""E2E tests for the SystemPromptBuilder integration in chat_server.

Covers:
- /api/bot100/system-prompt/preview endpoint shape + slash routing
- /api/bot100/tokens/count parity with the same context the chat stream uses
- ChatRequest.system_replace bypass behavior

We import the FastAPI app and drive it via TestClient — no real LLM call
is made (those routes are not exercised here).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BOT100_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(BOT100_ROOT / "src"))

# Ensure BOT100_HOME is set before importing the server module.
os.environ.setdefault("BOT100_HOME", str(BOT100_ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from bot100.server import chat_server  # noqa: E402

client = TestClient(chat_server.app)


# ── /system-prompt/preview ──────────────────────────────────────────────


def test_preview_default_returns_layered_prompt() -> None:
    resp = client.post("/api/bot100/system-prompt/preview", json={})
    assert resp.status_code == 200
    body = resp.json()
    assert body["builder_version"]
    assert body["compact"] is False
    assert body["disabled"] is False
    assert body["total_tokens"] > 0
    layer_names = [layer["name"] for layer in body["layers"]]
    # All static layers + L4_dynamic + L8 (no L7 because no slash)
    for required in (
        "L0_identity",
        "L1_runtime",
        "L2_discipline",
        "L3_user",
        "L4_tools_static",
        "L5_prospec",
        "L6_memory",
        "L4_tools_dynamic",
        "L8_runtime_facts",
    ):
        assert required in layer_names
    assert "L7_slash" not in layer_names
    assert "BOT100" in body["joined"]


def test_preview_compact_skips_l3_l5_l6() -> None:
    resp = client.post(
        "/api/bot100/system-prompt/preview",
        json={"builder_compact": True},
    )
    assert resp.status_code == 200
    layer_names = [layer["name"] for layer in resp.json()["layers"]]
    assert "L3_user" not in layer_names
    assert "L5_prospec" not in layer_names
    assert "L6_memory" not in layer_names


def test_preview_with_slash_expert_adds_l7() -> None:
    # Pick the first registered expert (test must work whatever the active set is).
    if not chat_server._EXPERTS_BY_ID:
        pytest.skip("No experts registered in this BOT100 home")
    expert_id = next(iter(chat_server._EXPERTS_BY_ID))
    resp = client.post(
        "/api/bot100/system-prompt/preview",
        json={"slash_expert": expert_id},
    )
    assert resp.status_code == 200
    body = resp.json()
    layer_names = [layer["name"] for layer in body["layers"]]
    assert "L7_slash" in layer_names
    l7 = next(layer for layer in body["layers"] if layer["name"] == "L7_slash")
    assert expert_id in l7["content"]
    assert "Route source: slash" in l7["content"]


def test_preview_unknown_expert_returns_404() -> None:
    resp = client.post(
        "/api/bot100/system-prompt/preview",
        json={"slash_expert": "DEFINITELY_NOT_A_REAL_EXPERT"},
    )
    assert resp.status_code == 404


def test_preview_extra_user_system_appended_at_tail() -> None:
    resp = client.post(
        "/api/bot100/system-prompt/preview",
        json={"extra_user_system": "TEST_TAIL_MARKER"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "user_extra_system" in [layer["name"] for layer in body["layers"]]
    assert body["joined"].rstrip().endswith("TEST_TAIL_MARKER")


# ── /tokens/count parity ────────────────────────────────────────────────


def test_tokens_count_uses_builder_by_default() -> None:
    """A token-count call with no system input still yields the full builder
    prompt — proving the builder is wired into the token meter."""
    resp = client.post(
        "/api/bot100/tokens/count",
        json={"messages": [{"role": "user", "content": "hi"}]},
    )
    assert resp.status_code == 200
    body = resp.json()
    # The token estimate should reflect a real BOT100 prompt (~4-6k system tokens).
    # If the builder were bypassed the system would be empty and total would be tiny.
    assert body["input_tokens"] > 1000


def test_tokens_count_system_replace_bypasses_builder() -> None:
    resp = client.post(
        "/api/bot100/tokens/count",
        json={
            "messages": [{"role": "user", "content": "hi"}],
            "system": "SHORT",
            "system_replace": True,
        },
    )
    assert resp.status_code == 200
    # With override = "SHORT" the system contribution is ~1 token, so
    # total tokens are tiny compared to the default-builder case.
    assert resp.json()["input_tokens"] < 100


def test_tokens_count_compact_smaller_than_full() -> None:
    full = client.post(
        "/api/bot100/tokens/count",
        json={"messages": [{"role": "user", "content": "hi"}]},
    ).json()["input_tokens"]
    compact = client.post(
        "/api/bot100/tokens/count",
        json={
            "messages": [{"role": "user", "content": "hi"}],
            "builder_compact": True,
        },
    ).json()["input_tokens"]
    assert compact < full


# ── system_replace round-trip via _ctx_from_request ─────────────────────


def test_ctx_from_request_replace_clears_extra() -> None:
    """system_replace should clear extra_user_system to avoid double-injection."""
    from bot100.server.chat_server import ChatMessage, ChatRequest, _ctx_from_request

    req = ChatRequest(
        messages=[ChatMessage(role="user", content="x")],
        system="OVERRIDE",
        system_replace=True,
    )
    ctx = _ctx_from_request(req, conv_id=None, slash_hint=None)
    assert ctx.replace_with == "OVERRIDE"
    assert ctx.extra_user_system == ""


def test_ctx_from_request_copies_expert_route_metadata() -> None:
    from bot100.server.chat_server import ChatMessage, ChatRequest, _ctx_from_request

    req = ChatRequest(messages=[ChatMessage(role="user", content="分析集采政策效果")])
    ctx = _ctx_from_request(
        req,
        conv_id="conv-route",
        slash_hint={
            "expert_id": "IEVBP",
            "description": "ITS analysis of VBP policies",
            "requires_pre_create": True,
            "stripped_text": "分析集采政策效果",
            "source": "intent_router",
            "confidence": 0.7,
            "matched_keywords": ["集采", "分析.*集采.*效果"],
        },
    )
    assert ctx.slash_expert == "IEVBP"
    assert ctx.slash_pre_create is True
    assert ctx.expert_route_source == "intent_router"
    assert ctx.expert_route_confidence == 0.7
    assert ctx.expert_route_keywords == ["集采", "分析.*集采.*效果"]


def test_natural_language_expert_route_matches_ievbp() -> None:
    if "IEVBP" not in chat_server._EXPERTS_BY_ID:
        pytest.skip("IEVBP expert not registered in this BOT100 home")

    messages = [{"role": "user", "content": "我要分析集采政策效果"}]
    routed, hint = chat_server._maybe_apply_expert_route(messages)
    assert routed == messages
    assert hint is not None
    assert hint["expert_id"] == "IEVBP"
    assert hint["source"] == "intent_router"
    assert hint["requires_pre_create"] is True
    assert hint["confidence"] >= 0.5
    assert hint["matched_keywords"]


def test_experts_endpoint_exposes_thesis_skill_experts() -> None:
    resp = client.get("/api/bot100/experts")
    assert resp.status_code == 200
    ids = {item["expert_id"] for item in resp.json()}
    assert {
        "POLICY_METHODS",
        "DRUG_PRICE_DB",
        "POLICY_GRAPH",
        "INTEGRATED_POLICY_RESEARCH",
    }.issubset(ids)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("请抽取医保支付标准材料的政策实体、关系和 issue-resolution 链条", "POLICY_GRAPH"),
        ("帮我为 PD-1 药价矩阵做来源发现、字段抽取和异常检测", "DRUG_PRICE_DB"),
        ("对这份政策文本做 content/context/process/actors 分析和政策工具分类", "POLICY_METHODS"),
        ("把药价数据库、Policy Graph 和方法学 Skill 串成端到端综合政策研究报告", "INTEGRATED_POLICY_RESEARCH"),
    ],
)
def test_natural_language_routes_to_thesis_skill_experts(
    text: str,
    expected: str,
) -> None:
    if expected not in chat_server._EXPERTS_BY_ID:
        pytest.skip(f"{expected} expert not registered in this BOT100 home")

    messages = [{"role": "user", "content": text}]
    routed, hint = chat_server._maybe_apply_expert_route(messages)
    assert routed == messages
    assert hint is not None
    assert hint["expert_id"] == expected
    assert hint["source"] == "intent_router"
    assert hint["confidence"] >= 0.5
    assert hint["matched_keywords"]


def test_natural_language_expert_route_no_match_is_noop() -> None:
    messages = [{"role": "user", "content": "今天天气不错"}]
    routed, hint = chat_server._maybe_apply_expert_route(messages)
    assert routed == messages
    assert hint is None
