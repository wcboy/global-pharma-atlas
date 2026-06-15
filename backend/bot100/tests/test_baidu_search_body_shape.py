"""Regression tests for BaiduSearchTool — request body shape.

Why this exists:

  Qianfan's `/v2/ai_search/web_search` endpoint is a chat-style API.
  Sending `{"query": "..."}` (the natural shape for a search tool) gets
  back a 400 with body `{"code":"InvalidArgument","message":"empty messages"}`.
  The tool MUST translate the user-facing `query` argument into the
  OpenAI-style `messages: [{"role":"user","content": <query>}]` shape
  before posting, otherwise every web_search call silently fails.

  The user reported exactly this regression on 2026-05-03; the fix was
  applied in `baidu_search.py:154` but a stale long-running chat_server
  was still loading the old in-memory module. This test makes the
  contract explicit so the wrong shape can't ship again.

Tests are pure-unit — they intercept the HTTP call via httpx.MockTransport
and assert on the JSON body the tool actually serializes. No live API key
or network is required.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

# BOT100 lays its package as `src/harness/...` rather than installing it,
# so we have to put `src/` on the path before importing.
_BOT100_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_BOT100_SRC) not in sys.path:
    sys.path.insert(0, str(_BOT100_SRC))

from bot100.harness.tools.baidu_search import BaiduSearchTool  # noqa: E402


def _capture_transport(
    captured: dict[str, Any],
    *,
    response_body: dict[str, Any] | None = None,
    status: int = 200,
) -> httpx.MockTransport:
    """MockTransport that records the request body + URL into `captured`
    and replies with a deterministic happy-path payload."""
    body = response_body if response_body is not None else {"references": []}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        try:
            captured["json"] = json.loads(request.content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            captured["json"] = None
        return httpx.Response(status_code=status, json=body)

    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def _stub_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tool early-rejects when the env var is missing — give it a placeholder
    so we exercise the request-construction path."""
    monkeypatch.setenv("QIANFAN_API_KEY", "test-key")


def _patched_post(monkeypatch: pytest.MonkeyPatch, captured: dict[str, Any]) -> None:
    """Replace httpx.Client with one whose transport is our recording mock."""
    real_client_cls = httpx.Client

    class _Capturing(real_client_cls):  # type: ignore[misc, valid-type]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs.pop("transport", None)
            super().__init__(*args, transport=_capture_transport(captured), **kwargs)

    monkeypatch.setattr(httpx, "Client", _Capturing)


# ---------------------------------------------------------------------------
# The headline regression: web_search must serialize messages, not query.
# ---------------------------------------------------------------------------


def test_web_search_sends_messages_not_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """User reproduction: agent passes `{query, access_mode}`. Body MUST
    contain a non-empty `messages` array; bare `query` would 400 with
    `empty messages`."""
    captured: dict[str, Any] = {}
    _patched_post(monkeypatch, captured)

    tool = BaiduSearchTool()
    result = tool.execute(
        {"query": "第十一批 国家药品集采 中选 结果 2026", "access_mode": "web_search"}
    )

    assert result.status == "success", result.error
    assert captured["url"].endswith("/v2/ai_search/web_search")
    body = captured["json"]
    assert isinstance(body, dict)
    # The crucial invariant.
    assert "messages" in body, f"web_search body missing `messages`; got {body!r}"
    assert isinstance(body["messages"], list)
    assert len(body["messages"]) >= 1
    first = body["messages"][0]
    assert first.get("role") == "user"
    assert first.get("content") == "第十一批 国家药品集采 中选 结果 2026"
    # And the bare `query` field MUST NOT be sent — that's what tripped
    # the original "empty messages" rejection.
    assert "query" not in body


def test_web_search_authorization_header_is_bearer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    _patched_post(monkeypatch, captured)
    tool = BaiduSearchTool()
    tool.execute({"query": "x", "access_mode": "web_search"})
    assert captured["headers"].get("authorization") == "Bearer test-key"
    assert captured["headers"].get("content-type", "").startswith("application/json")


def test_web_search_extra_merges_into_body(monkeypatch: pytest.MonkeyPatch) -> None:
    """`extra` should be merged on top of the base body so callers can
    add `resource_type_filter` / `enable_deep_search` without forking
    the tool."""
    captured: dict[str, Any] = {}
    _patched_post(monkeypatch, captured)
    tool = BaiduSearchTool()
    tool.execute(
        {
            "query": "test",
            "access_mode": "web_search",
            "extra": {"resource_type_filter": [{"type": "web", "top_k": 5}]},
        }
    )
    body = captured["json"]
    assert "messages" in body  # the fix isn't undone by extras
    assert body["resource_type_filter"] == [{"type": "web", "top_k": 5}]


# ---------------------------------------------------------------------------
# Other modes — sanity-check they still target the right URL + payload.
# ---------------------------------------------------------------------------


def test_ai_search_chat_uses_chat_completions_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    _patched_post(monkeypatch, captured)
    tool = BaiduSearchTool()
    tool.execute({"query": "q", "access_mode": "ai_search_chat"})
    assert captured["url"].endswith("/v2/ai_search/chat/completions")
    body = captured["json"]
    assert body.get("messages") == [{"role": "user", "content": "q"}]
    assert body.get("model")  # non-empty default
    assert body.get("search_source") == "baidu_search_v2"


def test_chat_completions_passes_user_supplied_messages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    _patched_post(monkeypatch, captured)
    tool = BaiduSearchTool()
    custom = [
        {"role": "system", "content": "You are concise."},
        {"role": "user", "content": "test"},
    ]
    tool.execute(
        {"query": "ignored-when-messages-passed", "access_mode": "chat_completions", "messages": custom}
    )
    body = captured["json"]
    assert body["messages"] == custom


def test_knowledgebases_search_requires_kb_id(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}
    _patched_post(monkeypatch, captured)
    tool = BaiduSearchTool()
    result = tool.execute({"query": "q", "access_mode": "knowledgebases_search"})
    assert result.status == "failed"
    assert "knowledge_base_id" in (result.error or "")


def test_knowledgebases_search_wraps_id_into_array(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    _patched_post(monkeypatch, captured)
    tool = BaiduSearchTool()
    tool.execute(
        {
            "query": "q",
            "access_mode": "knowledgebases_search",
            "knowledge_base_id": "kb-xyz",
        }
    )
    body = captured["json"]
    # Qianfan's actual field name is the plural; the tool maps the
    # singular agent-facing id → the plural REST field.
    assert body.get("knowledgebase_ids") == ["kb-xyz"]
    assert body.get("query") == "q"


def test_unknown_access_mode_fails_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}
    _patched_post(monkeypatch, captured)
    tool = BaiduSearchTool()
    result = tool.execute({"query": "q", "access_mode": "invented_mode"})
    assert result.status == "failed"
    assert "access_mode" in (result.error or "")


def test_missing_query_fails_before_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    _patched_post(monkeypatch, captured)
    tool = BaiduSearchTool()
    result = tool.execute({"query": "  "})
    assert result.status == "failed"
    assert captured == {}  # http_call_was_never_made
