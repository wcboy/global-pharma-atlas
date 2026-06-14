"""AgentRunner orchestration — model→tool loop, history persistence, caps."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

import pytest

from bot050.agents.client import AgentClient
from bot050.agents.events import (
    AgentEvent,
    MessageCompleteEvent,
    TextDeltaEvent,
    ToolUseEvent,
)
from bot050.agents.runner import AgentRunner
from bot050.persistence.repositories.agent_messages import AgentMessagesRepo
from bot050.persistence.types import AgentRole

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    import duckdb


class ScriptedClient(AgentClient):
    """Yields a pre-recorded sequence of event-lists, one per call.
    Useful for testing the runner without HTTP/JSON overhead."""

    def __init__(self, scripts: list[list[AgentEvent]]) -> None:
        self.scripts = scripts
        self.calls = 0

    async def chat_with_tools(
        self, *, messages, tools, system, max_tokens=4096
    ) -> AsyncIterator[AgentEvent]:
        if self.calls >= len(self.scripts):
            raise RuntimeError(f"ScriptedClient exhausted (only {len(self.scripts)} scripts)")
        script = self.scripts[self.calls]
        self.calls += 1
        for ev in script:
            yield ev


class RecordingClient(ScriptedClient):
    def __init__(self, scripts: list[list[AgentEvent]]) -> None:
        super().__init__(scripts)
        self.seen_messages: list[list[dict[str, Any]]] = []

    async def chat_with_tools(
        self, *, messages, tools, system, max_tokens=4096
    ) -> AsyncIterator[AgentEvent]:
        self.seen_messages.append(copy.deepcopy(messages))
        async for ev in super().chat_with_tools(
            messages=messages,
            tools=tools,
            system=system,
            max_tokens=max_tokens,
        ):
            yield ev


async def _drain(runner: AgentRunner, text: str) -> list[dict[str, Any]]:
    return [event async for event in runner.run(text)]


@pytest.mark.asyncio
async def test_text_only_turn_persists_user_and_assistant(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    client = ScriptedClient(
        [
            [
                TextDeltaEvent(text="你好"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "你好"}],
                ),
            ]
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=populated_scene["session_id"],
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
    )
    events = await _drain(runner, "hi")

    types = [e["type"] for e in events]
    assert "user_message_persisted" in types
    assert "text" in types
    assert "assistant_message_persisted" in types
    assert types[-1] == "done"
    assert events[-1]["stop_reason"] == "end_turn"

    # Two messages persisted (user + assistant).
    msgs = AgentMessagesRepo(conn).list_by_session(populated_scene["session_id"])
    assert [m.role for m in msgs] == [AgentRole.USER, AgentRole.ASSISTANT]


@pytest.mark.asyncio
async def test_turn_can_include_inline_image_content_blocks(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    image_block = {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/png",
            "data": "iVBORw0KGgo=",
        },
    }
    client = RecordingClient(
        [
            [
                TextDeltaEvent(text="已看图"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "已看图"}],
                ),
            ]
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=populated_scene["session_id"],
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
    )

    events = [
        event
        async for event in runner.run(
            "请识别图片里的政策条款",
            extra_user_content_blocks=[image_block],
        )
    ]

    assert events[0]["type"] == "user_message_persisted"
    assert events[0]["content"] == [
        {"type": "text", "text": "请识别图片里的政策条款"},
        image_block,
    ]
    assert client.seen_messages[0][-1]["content"] == [
        {"type": "text", "text": "请识别图片里的政策条款"},
        image_block,
    ]
    msgs = AgentMessagesRepo(conn).list_by_session(populated_scene["session_id"])
    assert msgs[0].content == [
        {"type": "text", "text": "请识别图片里的政策条款"},
        image_block,
    ]


@pytest.mark.asyncio
async def test_tool_call_executes_and_loops_to_final_text(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Turn 1: model calls query_graph. Turn 2: model produces text."""
    client = ScriptedClient(
        [
            [
                ToolUseEvent(id="tu_1", name="query_graph", input={}),
                MessageCompleteEvent(
                    stop_reason="tool_use",
                    content=[
                        {"type": "tool_use", "id": "tu_1", "name": "query_graph", "input": {}}
                    ],
                ),
            ],
            [
                TextDeltaEvent(text="共有 3 个实体"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "共有 3 个实体"}],
                ),
            ],
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=populated_scene["session_id"],
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
    )
    events = await _drain(runner, "how many?")
    types = [e["type"] for e in events]
    # Both iterations ran.
    assert types.count("iteration") == 2
    # Tool was called and completed.
    assert any(e["type"] == "tool_call_started" for e in events)
    assert any(e["type"] == "tool_call_completed" for e in events)
    # Final text emitted.
    assert any(e["type"] == "text" and e.get("text") == "共有 3 个实体" for e in events)
    assert events[-1]["type"] == "done"

    # Three rows persisted: user, assistant_with_tool_use, user_with_tool_result, assistant_text
    msgs = AgentMessagesRepo(conn).list_by_session(populated_scene["session_id"])
    assert [m.role for m in msgs] == [
        AgentRole.USER,  # user prompt
        AgentRole.ASSISTANT,  # tool_use
        AgentRole.USER,  # tool_result
        AgentRole.ASSISTANT,  # final text
    ]
    # The tool_result message must reference the right tool_use_id.
    tool_result_msg = msgs[2]
    assert tool_result_msg.content[0]["tool_use_id"] == "tu_1"


@pytest.mark.asyncio
async def test_unknown_tool_surfaces_error_to_model(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """If model calls a tool that doesn't exist, runner injects an error
    tool_result so the model can recover on the next turn."""
    client = ScriptedClient(
        [
            [
                ToolUseEvent(id="tu_1", name="nonsense_tool", input={}),
                MessageCompleteEvent(
                    stop_reason="tool_use",
                    content=[
                        {"type": "tool_use", "id": "tu_1", "name": "nonsense_tool", "input": {}}
                    ],
                ),
            ],
            [
                TextDeltaEvent(text="抱歉,我用错工具了"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "抱歉,我用错工具了"}],
                ),
            ],
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=populated_scene["session_id"],
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
    )
    events = await _drain(runner, "hi")
    failed = [e for e in events if e["type"] == "tool_call_failed"]
    assert len(failed) == 1
    assert "unknown tool" in failed[0]["error"]
    assert events[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_invalid_tool_input_does_not_crash_runner(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Pydantic validation failure on tool input → tool_call_failed event,
    runner continues (model gets a chance to retry)."""
    client = ScriptedClient(
        [
            [
                # find_entities requires `pattern` but model didn't provide it.
                ToolUseEvent(id="tu_1", name="find_entities", input={"limit": "not-an-int"}),
                MessageCompleteEvent(
                    stop_reason="tool_use",
                    content=[
                        {
                            "type": "tool_use",
                            "id": "tu_1",
                            "name": "find_entities",
                            "input": {"limit": "not-an-int"},
                        }
                    ],
                ),
            ],
            [
                TextDeltaEvent(text="出错了"),
                MessageCompleteEvent(
                    stop_reason="end_turn",
                    content=[{"type": "text", "text": "出错了"}],
                ),
            ],
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=populated_scene["session_id"],
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
    )
    events = await _drain(runner, "hi")
    failed = [e for e in events if e["type"] == "tool_call_failed"]
    assert len(failed) == 1
    assert "invalid input" in failed[0]["error"]


@pytest.mark.asyncio
async def test_max_iterations_caps_runaway_loop(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """If the model keeps calling tools forever, the runner must cap
    after max_iterations and emit a clear terminal event."""
    # Every script is the same — model never produces final text.
    repeating_script = [
        ToolUseEvent(id="tu_1", name="query_graph", input={}),
        MessageCompleteEvent(
            stop_reason="tool_use",
            content=[{"type": "tool_use", "id": "tu_1", "name": "query_graph", "input": {}}],
        ),
    ]
    client = ScriptedClient([repeating_script for _ in range(5)])
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=populated_scene["session_id"],
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
        max_iterations=3,
    )
    events = await _drain(runner, "loop forever")
    # Cap fired.
    assert any(e["type"] == "max_iterations_reached" and e["n"] == 3 for e in events)
    assert events[-1]["type"] == "done"
    assert events[-1]["stop_reason"] == "max_iterations"


@pytest.mark.asyncio
async def test_empty_content_with_max_tokens_stop_yields_budget_specific_error(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """Reasoning-model budget-exhaustion path: when the gateway returns
    MessageCompleteEvent with empty content and stop_reason='max_tokens',
    the runner must point the user at the actual fix (raise the budget),
    not the misleading "上游中断" suggestion."""
    client = ScriptedClient(
        [
            [
                MessageCompleteEvent(stop_reason="max_tokens", content=[]),
            ]
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=populated_scene["session_id"],
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
    )
    events = await _drain(runner, "analyze this giant file")
    errors = [e for e in events if e["type"] == "error"]
    assert len(errors) == 1
    msg = errors[0]["message"]
    assert "max_tokens" in msg
    assert "预算" in msg or "budget" in msg.lower()


@pytest.mark.asyncio
async def test_empty_content_with_other_stop_reason_yields_generic_error(
    conn: duckdb.DuckDBPyConnection, populated_scene: dict[str, str]
) -> None:
    """The non-budget empty-content path (e.g. upstream cut, end_turn
    with no content) should keep the original generic message — only
    the max_tokens path gets the budget-specific advice."""
    client = ScriptedClient(
        [
            [
                MessageCompleteEvent(stop_reason="end_turn", content=[]),
            ]
        ]
    )
    runner = AgentRunner(
        conn=conn,
        client=client,
        session_id=populated_scene["session_id"],
        scene_id=populated_scene["scene_id"],
        system_prompt="x",
    )
    events = await _drain(runner, "hi")
    errors = [e for e in events if e["type"] == "error"]
    assert len(errors) == 1
    msg = errors[0]["message"]
    # Generic branch points at upstream interruption, not budget tuning.
    assert "上游" in msg or "重试" in msg
    assert "max_completion_tokens" not in msg
