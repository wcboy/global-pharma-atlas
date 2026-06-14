"""AgentRunner — the model→tool→model orchestration loop.

One Runner instance per `turn` HTTP request. It:
  1. Loads conversation history from agent_messages
  2. Appends the new user message + persists it
  3. Calls AgentClient.chat_with_tools
  4. As ToolUseEvents arrive, executes tools against the live DB and
     buffers tool_result blocks
  5. After MessageCompleteEvent, persists the assistant message
  6. If stop_reason == "tool_use": injects tool_results as a user
     message and goes back to step 3
  7. If stop_reason == "end_turn" (or max iters hit): returns

Every event yielded to the route layer becomes one SSE frame for the
browser. The route is dumb — it just JSON-encodes and forwards.

Iteration cap (default 10) is a safety net against runaway loops; in
practice 1-3 iterations suffice for read-only Q&A.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from bot050.agents.compaction import KEEP_RECENT, summarize_messages
from bot050.agents.events import (
    MessageCompleteEvent,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolUseEvent,
)
from bot050.agents.tools.registry import ToolContext, tool_registry
from bot050.persistence.ids import new_id
from bot050.persistence.models import AgentMessage
from bot050.persistence.repositories.agent_messages import AgentMessagesRepo
from bot050.persistence.repositories.agent_sessions import AgentSessionsRepo
from bot050.persistence.types import AgentRole

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    import duckdb

    from bot050.agents.client import AgentClient

logger = logging.getLogger(__name__)

DEFAULT_MAX_ITERATIONS = 20


class AgentRunner:
    def __init__(
        self,
        *,
        conn: duckdb.DuckDBPyConnection,
        client: AgentClient,
        session_id: str,
        scene_id: str,
        system_prompt: str,
        max_iterations: int = DEFAULT_MAX_ITERATIONS,
        compact_threshold_tokens: int = 0,
        max_model_output_tokens: int = 16_384,
    ) -> None:
        self.conn = conn
        self.client = client
        self.session_id = session_id
        self.scene_id = scene_id
        self.system_prompt = system_prompt
        self.max_iterations = max_iterations
        # 0 disables auto-compact (used by tests + low-traffic dev). The
        # API factory injects the configured threshold from Settings.
        self.compact_threshold_tokens = compact_threshold_tokens
        self.max_model_output_tokens = max_model_output_tokens
        self._messages_repo = AgentMessagesRepo(conn)
        self._sessions_repo = AgentSessionsRepo(conn)
        self._tool_ctx = ToolContext(conn=conn, scene_id=scene_id, session_id=session_id)

    async def run(
        self,
        user_text: str,
        *,
        extra_user_content_blocks: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Execute one user turn. Yields outbound SSE event dicts.

        Outbound event types (these are the wire shape — distinct from
        AgentEvent which is the internal model-stream type):
          - {type: "user_message_persisted", id, content}
          - {type: "thinking", text}        (live token)
          - {type: "text", text}            (live token)
          - {type: "tool_call_started", tool_use_id, tool_name, input}
          - {type: "tool_call_completed", tool_use_id, result}
          - {type: "tool_call_failed", tool_use_id, error}
          - {type: "assistant_message_persisted", id, content}
          - {type: "iteration", n, max}     (one per loop iter)
          - {type: "done", stop_reason}     (end of turn)
          - {type: "error", message}        (terminal failure)
          - {type: "max_iterations_reached", n}
        """
        # Persist the user's text turn.
        ts = datetime.now(tz=UTC)
        user_content = [{"type": "text", "text": user_text}]
        if extra_user_content_blocks:
            user_content.extend(extra_user_content_blocks)
        user_msg = AgentMessage(
            id=new_id(),
            session_id=self.session_id,
            role=AgentRole.USER,
            content=user_content,
            ts=ts,
        )
        self._messages_repo.insert(user_msg)
        yield {
            "type": "user_message_persisted",
            "id": user_msg.id,
            "content": user_content,
        }

        # Build the wire-format messages array from full history.
        messages = self._build_wire_messages()
        tools = tool_registry.to_anthropic_specs()

        for iteration in range(1, self.max_iterations + 1):
            yield {"type": "iteration", "n": iteration, "max": self.max_iterations}

            assistant_content: list[dict[str, Any]] = []
            stop_reason = "unknown"
            # Real-time accumulators: needed to preserve partial output
            # when the SSE stream is closed by the client mid-turn (R2
            # barge-in). MessageCompleteEvent only fires on a clean
            # finish, so without this the entire reply is lost on cancel
            # and the model has no record of what it just said.
            partial_text_parts: list[str] = []
            partial_tool_uses: list[dict[str, Any]] = []
            got_complete = False
            try:
                async for event in self.client.chat_with_tools(
                    messages=messages,
                    tools=tools,
                    system=self.system_prompt,
                    max_tokens=self.max_model_output_tokens,
                ):
                    if isinstance(event, ThinkingDeltaEvent):
                        yield {"type": "thinking", "text": event.text}
                    elif isinstance(event, TextDeltaEvent):
                        partial_text_parts.append(event.text)
                        yield {"type": "text", "text": event.text}
                    elif isinstance(event, ToolUseEvent):
                        partial_tool_uses.append(
                            {
                                "type": "tool_use",
                                "id": event.id,
                                "name": event.name,
                                "input": event.input,
                            }
                        )
                        # Surface the call BEFORE executing — UI shows
                        # "🔧 calling find_entities..." immediately.
                        yield {
                            "type": "tool_call_started",
                            "tool_use_id": event.id,
                            "tool_name": event.name,
                            "input": event.input,
                        }
                    elif isinstance(event, MessageCompleteEvent):
                        assistant_content = event.content
                        stop_reason = event.stop_reason
                        got_complete = True
                        if event.usage:
                            self._sessions_repo.record_turn_usage(
                                self.session_id,
                                input_tokens=event.usage.get("input_tokens", 0),
                                output_tokens=event.usage.get("output_tokens", 0),
                            )
            except Exception as exc:
                logger.exception("agent client call failed")
                yield {"type": "error", "message": f"{type(exc).__name__}: {exc}"}
                return
            finally:
                # Cancellation path: client closed the SSE stream before
                # MessageCompleteEvent fired (browser tab closed, user
                # hit "stop", new turn started, etc.). We must NOT lose
                # what the model already produced — persist text + any
                # completed tool_use blocks with an interruption marker
                # so subsequent turns have the right context. Sync DB
                # insert is safe in `finally` even under GeneratorExit.
                #
                # NB partial_tool_uses entries are only in here if the
                # client emitted ToolUseEvent during the stream (i.e.
                # the args were already fully decoded). Drop them
                # nonetheless: persisting tool_use without the matching
                # tool_result breaks Anthropic + OpenAI replay invariants
                # — the next turn would 400 because tool_use_id has no
                # paired tool_result. Text-only partial is the safe shape.
                if not got_complete and partial_text_parts:
                    interrupted_text = "".join(partial_text_parts) + "\n\n[已中断]"
                    try:
                        self._messages_repo.insert(
                            AgentMessage(
                                id=new_id(),
                                session_id=self.session_id,
                                role=AgentRole.ASSISTANT,
                                content=[{"type": "text", "text": interrupted_text}],
                                ts=datetime.now(tz=UTC),
                            )
                        )
                    except Exception:
                        logger.exception("runner: failed to persist partial assistant on cancel")

            # Defensive: if the model returned nothing usable (no text,
            # no tool_use — happens when the entire token budget went
            # to thinking, or upstream cancellation killed the stream
            # before content arrived), surface a friendly error and
            # bail. We must NOT persist an empty content[] — MiMo's
            # OpenAI gateway 400s on replay of such rows, and even on
            # GLM it would teach the model that empty turns are valid
            # output.
            #
            # Branch on stop_reason so the user gets the actionable
            # advice that matches their actual failure mode: budget
            # exhaustion needs `max_completion_tokens` raised, while
            # truly empty end_turn / cut streams need a retry.
            if not assistant_content:
                if stop_reason == "max_tokens":
                    err_msg = (
                        "模型在思考过程中消耗了全部 token 预算 "
                        "(stop_reason=max_tokens)，未输出任何文本或工具调用。"
                        "请调高 max_completion_tokens 预算 "
                        "(BOT050_MIMO_MAX_COMPLETION_TOKENS) 或缩窄你的提问。"
                    )
                else:
                    err_msg = (
                        "模型没有返回任何文本或工具调用 "
                        f"(stop_reason={stop_reason}; 可能上游中断)。"
                        "请重试或换一个模型。"
                    )
                yield {"type": "error", "message": err_msg}
                return

            # Persist assistant turn (may contain text + tool_use blocks).
            assistant_msg = AgentMessage(
                id=new_id(),
                session_id=self.session_id,
                role=AgentRole.ASSISTANT,
                content=assistant_content,
                ts=datetime.now(tz=UTC),
            )
            self._messages_repo.insert(assistant_msg)
            yield {
                "type": "assistant_message_persisted",
                "id": assistant_msg.id,
                "content": assistant_content,
            }
            messages.append({"role": "assistant", "content": assistant_content})

            # If the model didn't request any tools, the turn is done.
            tool_blocks = [b for b in assistant_content if b.get("type") == "tool_use"]
            if not tool_blocks:
                yield {"type": "done", "stop_reason": stop_reason}
                # Auto-compact AFTER the turn closes so the indicator
                # ticks down on the same screen as the message that
                # triggered it. Compact failures are non-fatal — the
                # session still works, the next turn will just retry
                # the threshold check.
                async for ev in self._maybe_compact():
                    yield ev
                return

            # Execute every requested tool, build tool_result content.
            tool_results: list[dict[str, Any]] = []
            for tb in tool_blocks:
                tool_id = tb.get("id", "")
                tool_name = tb.get("name", "")
                tool_input = tb.get("input", {})
                try:
                    td = tool_registry.get(tool_name)
                except KeyError:
                    err = f"unknown tool: {tool_name!r}"
                    yield {
                        "type": "tool_call_failed",
                        "tool_use_id": tool_id,
                        "error": err,
                    }
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_id,
                            "content": err,
                            "is_error": True,
                        }
                    )
                    continue

                try:
                    parsed = td.input_schema.model_validate(tool_input)
                except ValidationError as ve:
                    err = f"invalid input: {ve}"
                    yield {
                        "type": "tool_call_failed",
                        "tool_use_id": tool_id,
                        "error": err,
                    }
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_id,
                            "content": err,
                            "is_error": True,
                        }
                    )
                    continue

                try:
                    handler_return = await td.handler(self._tool_ctx, parsed)
                except Exception as exc:
                    logger.exception("tool %r failed", tool_name)
                    err = f"{type(exc).__name__}: {exc}"
                    yield {
                        "type": "tool_call_failed",
                        "tool_use_id": tool_id,
                        "error": err,
                    }
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_id,
                            "content": err,
                            "is_error": True,
                        }
                    )
                    continue

                # Handlers return (result, sse_events). The events fire
                # BEFORE tool_call_completed so the canvas applies the
                # draft mutation before the chat panel marks the call
                # done — keeps "agent says X done" and "canvas shows X"
                # in lockstep.
                result, sse_events = handler_return
                for ev in sse_events:
                    yield ev
                # Tool result is sent to the model as a STRING (Anthropic's
                # spec — content can also be a content-block list, but
                # JSON-as-string is the simpler shape for tool output).
                result_str = json.dumps(result, ensure_ascii=False)
                yield {
                    "type": "tool_call_completed",
                    "tool_use_id": tool_id,
                    "result": result,
                }
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_id,
                        "content": result_str,
                    }
                )

            # Persist tool_result as a "user"-role message (Anthropic's
            # convention) and continue the loop for the next model turn.
            tool_msg = AgentMessage(
                id=new_id(),
                session_id=self.session_id,
                role=AgentRole.USER,
                content=tool_results,
                ts=datetime.now(tz=UTC),
            )
            self._messages_repo.insert(tool_msg)
            messages.append({"role": "user", "content": tool_results})

        # Loop fell through max_iterations without a clean exit.
        yield {"type": "max_iterations_reached", "n": self.max_iterations}
        yield {"type": "done", "stop_reason": "max_iterations"}

    def _build_wire_messages(self) -> list[dict[str, Any]]:
        """Replay alive (non-superseded) persisted messages as Anthropic-
        format wire array.

        Past thinking blocks are NOT included (they're not persisted —
        see GLMAgentClient comment). Past tool_use and tool_result
        blocks ARE included so the model has context on what already
        happened. This is what makes the agent multi-turn aware after
        a page refresh.

        Auto-compact (Slice G.2) marks older messages superseded and
        inserts a synthetic summary message; the default `list_by_session`
        filter hides the originals so this builder naturally sees the
        compacted timeline.
        """
        out: list[dict[str, Any]] = []
        for msg in self._messages_repo.list_by_session(self.session_id):
            out.append({"role": msg.role.value, "content": msg.content})
        return out

    async def _maybe_compact(self) -> AsyncIterator[dict[str, Any]]:
        """If the session's last-turn input exceeded the threshold,
        summarise older messages and mark them superseded.

        Yields:
          - {type: 'compact_started'} immediately on threshold cross
          - {type: 'compact_complete', summary, superseded_count, ...}
            after the summary message has been persisted

        Or yields nothing when no compaction is needed (under threshold,
        too few messages to compact, or the gateway returned an empty
        summary). All branches are tolerant of failure — auto-compact
        is best-effort, not load-bearing.
        """
        threshold = self.compact_threshold_tokens
        if threshold <= 0:
            return  # auto-compact disabled
        try:
            session = self._sessions_repo.get(self.session_id)
        except Exception:
            logger.exception("compact: failed to load session")
            return
        if session.last_turn_input_tokens <= threshold:
            return

        all_msgs = self._messages_repo.list_by_session(self.session_id)
        if len(all_msgs) <= KEEP_RECENT:
            # Threshold tripped on a tiny history — likely huge attached
            # context in a single message; compaction here would lose
            # the only thing the user just said. Skip.
            return

        older = all_msgs[:-KEEP_RECENT]
        yield {"type": "compact_started", "messages_to_summarize": len(older)}

        try:
            summary_text = await summarize_messages(self.client, older)
        except Exception as exc:
            logger.exception("compact: summarizer call failed")
            yield {
                "type": "compact_failed",
                "error": f"{type(exc).__name__}: {exc}",
            }
            return

        if not summary_text:
            yield {"type": "compact_failed", "error": "empty summary returned"}
            return

        summary_msg = AgentMessage(
            id=new_id(),
            session_id=self.session_id,
            role=AgentRole.ASSISTANT,
            content=[
                {
                    "type": "text",
                    "text": (f"📦 已自动压缩 {len(older)} 条历史消息。\n\n摘要：{summary_text}"),
                },
            ],
            ts=datetime.now(tz=UTC),
        )
        self._messages_repo.insert(summary_msg)
        self._messages_repo.mark_superseded([m.id for m in older])
        # Reset the last-turn counter — next turn will set it correctly
        # from the new (smaller) prompt and the UI pill drops back into
        # the green band.
        self._sessions_repo.record_turn_usage(self.session_id, input_tokens=0, output_tokens=0)

        yield {
            "type": "compact_complete",
            "summary": summary_text,
            "superseded_count": len(older),
            "summary_message_id": summary_msg.id,
        }
