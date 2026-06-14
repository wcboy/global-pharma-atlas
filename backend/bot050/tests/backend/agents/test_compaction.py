"""Auto-compact summarization (Slice G.2).

Tests the threshold trigger, the superseded marking, the synthetic
summary message insertion, and the prompt-builder's filtering.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest

from bot050.agents.client import AgentClient
from bot050.agents.events import (
    AgentEvent,
    MessageCompleteEvent,
    TextDeltaEvent,
)
from bot050.agents.runner import AgentRunner
from bot050.persistence.ids import new_id
from bot050.persistence.models import AgentMessage
from bot050.persistence.repositories.agent_messages import AgentMessagesRepo
from bot050.persistence.repositories.agent_sessions import AgentSessionsRepo
from bot050.persistence.types import AgentRole

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    import duckdb


class ScriptedClient(AgentClient):
    """Yields a pre-recorded sequence of event-lists. Each chat_with_tools
    call consumes one script. The compactor uses tools=[] so its call
    consumes the next script slot too."""

    def __init__(self, scripts: list[list[AgentEvent]]) -> None:
        self.scripts = scripts
        self.calls = 0
        self.last_messages: list[dict[str, Any]] = []
        self.last_tools: list[dict[str, Any]] = []

    async def chat_with_tools(
        self, *, messages, tools, system, max_tokens=4096
    ) -> AsyncIterator[AgentEvent]:
        if self.calls >= len(self.scripts):
            raise RuntimeError(f"ScriptedClient exhausted at call {self.calls}")
        # Snapshot — the runner mutates `messages` after we return, so
        # storing the reference would alias the post-mutation state.
        self.last_messages = list(messages)
        self.last_tools = tools
        script = self.scripts[self.calls]
        self.calls += 1
        for ev in script:
            yield ev


def _seed_history(conn: duckdb.DuckDBPyConnection, session_id: str, n: int) -> list[str]:
    """Insert n alternating user/assistant text messages with monotonically
    increasing timestamps, return their ids in order."""
    repo = AgentMessagesRepo(conn)
    base = datetime.now(tz=UTC).replace(microsecond=0)
    ids: list[str] = []
    for i in range(n):
        msg_id = new_id()
        role = AgentRole.USER if i % 2 == 0 else AgentRole.ASSISTANT
        repo.insert(
            AgentMessage(
                id=msg_id,
                session_id=session_id,
                role=role,
                content=[{"type": "text", "text": f"old message {i}"}],
                ts=base.replace(second=i % 60),
            )
        )
        ids.append(msg_id)
    return ids


@pytest.mark.asyncio
async def test_compact_below_threshold_is_no_op(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """When last_turn_input_tokens stays under the threshold, the
    compactor doesn't emit events and doesn't supersede anything."""
    session_id = populated_scene["session_id"]
    AgentSessionsRepo(conn).record_turn_usage(session_id, input_tokens=50, output_tokens=10)
    _seed_history(conn, session_id, n=20)

    client = ScriptedClient(
        [
            [
                TextDeltaEvent(text="hi"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "hi"}],
                    usage={"input_tokens": 100, "output_tokens": 5},
                ),
            ]
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=session_id,
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
        compact_threshold_tokens=1000,
    )
    events = [e async for e in runner.run("ping")]

    types = [e["type"] for e in events]
    assert "compact_started" not in types
    assert "compact_complete" not in types

    repo = AgentMessagesRepo(conn)
    alive = repo.list_by_session(session_id)
    # 20 seeded + 1 user (from runner) + 1 assistant (from runner) = 22
    assert len(alive) == 22


@pytest.mark.asyncio
async def test_compact_when_over_threshold_summarizes_older_messages(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """The first chat_with_tools call returns a normal turn with usage
    over the threshold. The second call (compaction) returns a summary
    text. Older messages should be marked superseded; a synthetic
    summary message should be appended."""
    session_id = populated_scene["session_id"]
    _seed_history(conn, session_id, n=20)

    client = ScriptedClient(
        [
            # Turn 1 — normal reply, usage trips threshold
            [
                TextDeltaEvent(text="ok"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "ok"}],
                    usage={"input_tokens": 9000, "output_tokens": 5},
                ),
            ],
            # Turn 2 — summarizer call (no tools requested)
            [
                TextDeltaEvent(text="用户讨论了商保结算流程。"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "用户讨论了商保结算流程。"}],
                ),
            ],
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=session_id,
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
        compact_threshold_tokens=1000,
    )
    events = [e async for e in runner.run("继续")]

    types = [e["type"] for e in events]
    assert "compact_started" in types
    assert "compact_complete" in types
    started_idx = types.index("compact_started")
    complete_idx = types.index("compact_complete")
    assert events[complete_idx]["superseded_count"] > 0
    assert events[started_idx]["messages_to_summarize"] > 0
    assert "用户讨论了商保结算流程" in events[complete_idx]["summary"]

    # Older messages now superseded.
    repo = AgentMessagesRepo(conn)
    alive_ids = {m.id for m in repo.list_by_session(session_id)}
    archived = repo.list_by_session(session_id, include_superseded=True)
    superseded_count = sum(1 for m in archived if m.superseded_at is not None)
    assert superseded_count > 0
    # The synthetic summary message appears in the alive list.
    summaries = [
        m
        for m in repo.list_by_session(session_id)
        if any(
            "已自动压缩" in (b.get("text", "") if b.get("type") == "text" else "")
            for b in m.content
        )
    ]
    assert len(summaries) == 1
    assert summaries[0].id in alive_ids


@pytest.mark.asyncio
async def test_compact_skips_when_history_too_short(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Threshold tripping on a 2-message session shouldn't compact —
    we'd lose the only conversation context the user just sent."""
    session_id = populated_scene["session_id"]

    client = ScriptedClient(
        [
            [
                TextDeltaEvent(text="ok"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "ok"}],
                    usage={"input_tokens": 50000, "output_tokens": 5},
                ),
            ]
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=session_id,
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
        compact_threshold_tokens=1000,
    )
    events = [e async for e in runner.run("hi")]

    types = [e["type"] for e in events]
    assert "compact_started" not in types
    assert "compact_complete" not in types


@pytest.mark.asyncio
async def test_compact_disabled_when_threshold_is_zero(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """A threshold of 0 (default for tests + low-traffic dev) disables
    auto-compact regardless of usage."""
    session_id = populated_scene["session_id"]
    _seed_history(conn, session_id, n=20)
    client = ScriptedClient(
        [
            [
                TextDeltaEvent(text="ok"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "ok"}],
                    usage={"input_tokens": 999_999, "output_tokens": 5},
                ),
            ]
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=session_id,
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
        # default 0 means compact disabled
    )
    events = [e async for e in runner.run("hi")]
    types = [e["type"] for e in events]
    assert "compact_started" not in types


@pytest.mark.asyncio
async def test_runner_prompt_builder_excludes_superseded(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """After compaction marks messages superseded, the next turn's
    prompt-builder should NOT include them."""
    session_id = populated_scene["session_id"]
    older_ids = _seed_history(conn, session_id, n=10)
    AgentMessagesRepo(conn).mark_superseded(older_ids[:6])

    client = ScriptedClient(
        [
            [
                TextDeltaEvent(text="ok"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "ok"}],
                ),
            ]
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=session_id,
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
    )
    [e async for e in runner.run("hi")]

    # The wire array should contain ONLY the 4 alive seed messages + the
    # newly-persisted user "hi" message — 5 total.
    assert len(client.last_messages) == 5
