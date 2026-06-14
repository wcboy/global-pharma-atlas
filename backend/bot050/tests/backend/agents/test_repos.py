"""AgentSessionsRepo + AgentMessagesRepo CRUD."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bot050.persistence.ids import new_id
from bot050.persistence.models import AgentMessage, AgentSession
from bot050.persistence.repositories.agent_messages import AgentMessagesRepo
from bot050.persistence.repositories.agent_sessions import AgentSessionsRepo
from bot050.persistence.repositories.base import NotFoundError
from bot050.persistence.types import AgentRole

if TYPE_CHECKING:
    import duckdb


def test_session_insert_get_roundtrip(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    repo = AgentSessionsRepo(conn)
    got = repo.get(populated_scene["session_id"])
    assert got.scene_id == populated_scene["scene_id"]
    assert got.title == "测试会话"


def test_session_get_missing_raises_notfound(conn: duckdb.DuckDBPyConnection) -> None:
    with pytest.raises(NotFoundError):
        AgentSessionsRepo(conn).get("does-not-exist")


def test_session_list_by_scene_orders_desc(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    # Add a second session to the same scene; newer must come first.
    ts2 = datetime.now(tz=UTC)
    repo = AgentSessionsRepo(conn)
    repo.insert(
        AgentSession(
            id=new_id(),
            scene_id=populated_scene["scene_id"],
            title="第二个会话",
            created_at=ts2,
            updated_at=ts2,
        )
    )
    items = repo.list_by_scene(populated_scene["scene_id"])
    assert len(items) == 2
    # Most-recently-created first.
    assert items[0].title == "第二个会话"
    assert items[1].title == "测试会话"


def test_session_update_title_and_settings(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    repo = AgentSessionsRepo(conn)
    repo.update_title(populated_scene["session_id"], "改名了")
    repo.update_settings(populated_scene["session_id"], {"global_memory": True, "model": "GLM-5.1"})
    got = repo.get(populated_scene["session_id"])
    assert got.title == "改名了"
    assert got.settings == {"global_memory": True, "model": "GLM-5.1"}


def test_session_record_turn_usage_sets_input_adds_output(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Slice G.1 — input_tokens is SET (each GLM turn re-sends full
    history, so per-turn input IS the current context size). Output
    is summed across turns for billing."""
    repo = AgentSessionsRepo(conn)
    sid = populated_scene["session_id"]

    # Fresh session starts at zero.
    assert repo.get(sid).last_turn_input_tokens == 0
    assert repo.get(sid).cumulative_output_tokens == 0

    repo.record_turn_usage(sid, input_tokens=1234, output_tokens=56)
    repo.record_turn_usage(sid, input_tokens=2000, output_tokens=10)

    got = repo.get(sid)
    # Input: SET to most recent turn's value, NOT the sum.
    assert got.last_turn_input_tokens == 2000
    # Output: still cumulative.
    assert got.cumulative_output_tokens == 66


def test_session_record_turn_usage_clamps_negative(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """A misbehaving provider must never push counters below zero."""
    repo = AgentSessionsRepo(conn)
    sid = populated_scene["session_id"]
    repo.record_turn_usage(sid, input_tokens=100, output_tokens=10)
    repo.record_turn_usage(sid, input_tokens=-500, output_tokens=-999)

    got = repo.get(sid)
    assert got.last_turn_input_tokens == 0  # clamped from -500
    assert got.cumulative_output_tokens == 10  # unchanged (delta clamped to 0)


def test_session_soft_delete_filters_from_list(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    repo = AgentSessionsRepo(conn)
    repo.soft_delete(populated_scene["session_id"])
    assert repo.list_by_scene(populated_scene["scene_id"]) == []
    # But get() still returns it (with deleted_at set) — that's the
    # contract the API layer relies on for 404 vs deleted-state error.
    got = repo.get(populated_scene["session_id"])
    assert got.deleted_at is not None


def test_messages_insert_and_list_in_order(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    repo = AgentMessagesRepo(conn)
    sid = populated_scene["session_id"]
    ts = datetime.now(tz=UTC)
    for i, role in enumerate([AgentRole.USER, AgentRole.ASSISTANT, AgentRole.USER]):
        repo.insert(
            AgentMessage(
                id=new_id(),
                session_id=sid,
                role=role,
                content=[{"type": "text", "text": f"m{i}"}],
                ts=ts,
            )
        )
    msgs = repo.list_by_session(sid)
    assert len(msgs) == 3
    assert [m.role for m in msgs] == [
        AgentRole.USER,
        AgentRole.ASSISTANT,
        AgentRole.USER,
    ]
    assert [m.content[0]["text"] for m in msgs] == ["m0", "m1", "m2"]


def test_messages_count_by_session(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    repo = AgentMessagesRepo(conn)
    sid = populated_scene["session_id"]
    assert repo.count_by_session(sid) == 0
    ts = datetime.now(tz=UTC)
    repo.insert(
        AgentMessage(
            id=new_id(),
            session_id=sid,
            role=AgentRole.USER,
            content=[{"type": "text", "text": "x"}],
            ts=ts,
        )
    )
    assert repo.count_by_session(sid) == 1


def test_messages_preserve_complex_content_blocks(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Tool-use blocks have nested dicts; verify JSON column round-trip."""
    repo = AgentMessagesRepo(conn)
    ts = datetime.now(tz=UTC)
    complex_content = [
        {"type": "text", "text": "let me check"},
        {
            "type": "tool_use",
            "id": "tu_abc",
            "name": "find_entities",
            "input": {"pattern": "保险", "limit": 10},
        },
    ]
    repo.insert(
        AgentMessage(
            id=new_id(),
            session_id=populated_scene["session_id"],
            role=AgentRole.ASSISTANT,
            content=complex_content,
            ts=ts,
        )
    )
    msgs = repo.list_by_session(populated_scene["session_id"])
    assert msgs[0].content == complex_content
