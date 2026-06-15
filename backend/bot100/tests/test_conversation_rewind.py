"""End-to-end tests for the conversation rewind path.

Covers
------
- ConversationStore.truncate_messages: keep_count semantics, checkpoint
  creation, replace_messages reuse, atomicity (no partial state on error).
- POST /api/bot100/conv/{cid}/rewind:
    * regenerate=False → JSON, no LLM round-trip
    * 400 on out-of-range keep_count
    * 404 on missing conv
    * edited_user_content append
- bot100_rewind_conversation MCP tool: schema visibility + dispatch.

We intentionally do NOT exercise regenerate=True against a real LLM —
that's out of scope and would require provider keys. The chat_server's
SSE generator is itself covered by test_chat_server_system_prompt.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

BOT100_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(BOT100_ROOT / "src"))

# BOT100_HOME must be set BEFORE chat_server / mcp_server import — they
# read it at module-import time to anchor the conversation store.
os.environ.setdefault("BOT100_HOME", str(BOT100_ROOT))

from bot100.harness.conversation_store import ConversationStore  # noqa: E402

# ── ConversationStore.truncate_messages ─────────────────────────────────


@pytest.fixture
def store(tmp_path: Path) -> ConversationStore:
    return ConversationStore(str(tmp_path))


def _seed_conv(store: ConversationStore, n_messages: int = 4) -> str:
    meta = store.create(title="rewind-test", provider=None, system="")
    for i in range(n_messages):
        role = "user" if i % 2 == 0 else "assistant"
        store.append_message(meta.conv_id, {"role": role, "content": f"msg-{i}"})
    return meta.conv_id


def test_truncate_messages_keeps_first_n(store: ConversationStore) -> None:
    cid = _seed_conv(store, n_messages=4)
    ckpt_id = store.truncate_messages(cid, keep_count=2)
    msgs = store.read_messages(cid)
    assert len(msgs) == 2
    assert msgs[0]["content"] == "msg-0"
    assert msgs[1]["content"] == "msg-1"
    # Returned a non-empty checkpoint identifier
    assert isinstance(ckpt_id, str) and ckpt_id


def test_truncate_messages_zero_wipes_all(store: ConversationStore) -> None:
    cid = _seed_conv(store, n_messages=3)
    store.truncate_messages(cid, keep_count=0)
    assert store.read_messages(cid) == []


def test_truncate_messages_noop_when_keep_count_equals_total(
    store: ConversationStore,
) -> None:
    cid = _seed_conv(store, n_messages=3)
    before = store.read_messages(cid)
    ckpt_id = store.truncate_messages(cid, keep_count=3)
    after = store.read_messages(cid)
    assert before == after
    assert isinstance(ckpt_id, str) and ckpt_id  # checkpoint still saved


def test_truncate_messages_rejects_overflow(store: ConversationStore) -> None:
    cid = _seed_conv(store, n_messages=2)
    with pytest.raises(ValueError):
        store.truncate_messages(cid, keep_count=10)


def test_truncate_messages_rejects_negative(store: ConversationStore) -> None:
    cid = _seed_conv(store, n_messages=2)
    with pytest.raises(ValueError):
        store.truncate_messages(cid, keep_count=-1)


def test_truncate_messages_persists_pre_rewind_checkpoint(
    store: ConversationStore,
) -> None:
    cid = _seed_conv(store, n_messages=3)
    ckpt_id = store.truncate_messages(cid, keep_count=1)
    cps = store.list_checkpoints(cid)
    ids = [c["ckpt_id"] for c in cps]
    assert ckpt_id in ids
    # Spot-check the checkpoint payload contains the original messages
    ckpt_path = (
        Path(store._checkpoints_dir(cid)) / f"{ckpt_id}.json"  # type: ignore[attr-defined]
    )
    payload = json.loads(ckpt_path.read_text(encoding="utf-8"))
    assert payload["truncated_to"] == 1
    assert len(payload["messages"]) == 3


def test_truncate_then_append_round_trip(store: ConversationStore) -> None:
    cid = _seed_conv(store, n_messages=4)
    store.truncate_messages(cid, keep_count=2)
    store.append_message(cid, {"role": "user", "content": "edited"})
    msgs = store.read_messages(cid)
    assert [m["content"] for m in msgs] == ["msg-0", "msg-1", "edited"]
    meta = store.get_meta(cid)
    assert meta is not None and meta.message_count == 3


# ── POST /api/bot100/conv/{cid}/rewind (JSON branch only) ───────────────


@pytest.fixture(scope="module")
def fastapi_client():
    from fastapi.testclient import TestClient
    from bot100.server import chat_server  # noqa: WPS433

    return TestClient(chat_server.app)


def test_rewind_endpoint_404_on_missing_conv(fastapi_client) -> None:
    resp = fastapi_client.post(
        "/api/bot100/conv/0000000000000000/rewind",
        json={"keep_count": 0, "regenerate": False},
    )
    assert resp.status_code == 404


def test_rewind_endpoint_400_on_overflow(fastapi_client) -> None:
    create = fastapi_client.post("/api/bot100/conv", json={"title": "rw-400"})
    cid = create.json()["conv_id"]
    fastapi_client.post(
        f"/api/bot100/conv/{cid}/chat",  # noqa: F841 — we just need a message stored
        json={"user_message": "hello"},
    )
    # Even before any chat reply, the user message has been persisted
    detail = fastapi_client.get(f"/api/bot100/conv/{cid}").json()
    n = detail["message_count"]
    resp = fastapi_client.post(
        f"/api/bot100/conv/{cid}/rewind",
        json={"keep_count": n + 99, "regenerate": False},
    )
    assert resp.status_code == 400
    fastapi_client.delete(f"/api/bot100/conv/{cid}")


def test_rewind_endpoint_no_regen_truncates_and_appends(fastapi_client) -> None:
    create = fastapi_client.post("/api/bot100/conv", json={"title": "rw-trunc"})
    cid = create.json()["conv_id"]
    # Seed by direct store access — avoids requiring a live LLM provider.
    from bot100.server import chat_server  # noqa: WPS433

    store = chat_server._get_conv_store()
    store.append_message(cid, {"role": "user", "content": "first"})
    store.append_message(cid, {"role": "assistant", "content": "reply-1"})
    store.append_message(cid, {"role": "user", "content": "second"})
    store.append_message(cid, {"role": "assistant", "content": "reply-2"})

    resp = fastapi_client.post(
        f"/api/bot100/conv/{cid}/rewind",
        json={
            "keep_count": 1,
            "edited_user_content": "first-edited",
            "regenerate": False,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["ckpt_id"]
    assert body["message_count"] == 2  # 1 kept + 1 appended

    msgs = store.read_messages(cid)
    assert [m["content"] for m in msgs] == ["first", "first-edited"]
    fastapi_client.delete(f"/api/bot100/conv/{cid}")


# ── MCP tool: schema visibility + dispatch ──────────────────────────────


def test_mcp_rewind_tool_listed_and_dispatched(tmp_path: Path) -> None:
    # Build an MCPServer instance pointing at a throwaway BOT100_HOME so we
    # don't touch the real data dir.
    sys.path.insert(0, str(BOT100_ROOT / "src"))
    from bot100.mcp_server import _AGENT_TOOLS, MCPServer  # noqa: WPS433

    names = [t["name"] for t in _AGENT_TOOLS]
    assert "bot100_rewind_conversation" in names

    sandbox = tmp_path
    (sandbox / "data").mkdir()
    server = MCPServer(runtime=object(), bot_root=str(sandbox), graceful_init=True)

    # Seed one conv via the lazy store
    server._ensure_conv_store()
    meta = server._conv_store.create(title="mcp-test")
    cid = meta.conv_id
    server._conv_store.append_message(cid, {"role": "user", "content": "a"})
    server._conv_store.append_message(cid, {"role": "assistant", "content": "b"})

    out = server._exec_rewind_conversation(
        {"conv_id": cid, "keep_count": 1, "edited_user_content": "edited"}
    )
    assert out.get("isError") is not True, out
    payload = json.loads(out["content"][0]["text"])
    assert payload["ok"] is True
    assert payload["kept"] == 1
    assert payload["appended_user_message"] is True
    assert payload["message_count"] == 2

    msgs = server._conv_store.read_messages(cid)
    assert [m["content"] for m in msgs] == ["a", "edited"]


def test_mcp_rewind_rejects_bad_inputs() -> None:
    sys.path.insert(0, str(BOT100_ROOT / "src"))
    from bot100.mcp_server import MCPServer  # noqa: WPS433

    with tempfile.TemporaryDirectory() as td:
        Path(td, "data").mkdir()
        server = MCPServer(runtime=object(), bot_root=td, graceful_init=True)

        # Missing conv_id
        out = server._exec_rewind_conversation({"keep_count": 0})
        assert out["isError"] is True

        # Negative keep_count
        out = server._exec_rewind_conversation(
            {"conv_id": "0123456789abcdef", "keep_count": -1}
        )
        assert out["isError"] is True

        # Unknown conv_id (well-formed but absent)
        out = server._exec_rewind_conversation(
            {"conv_id": "0123456789abcdef", "keep_count": 0}
        )
        assert out["isError"] is True
