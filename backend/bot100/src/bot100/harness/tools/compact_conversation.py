"""CompactConversationTool — summarise old turns to free context budget.

Mirrors Claude Code's `/compact` semantics:
1. Read the conversation's full message log.
2. Ask the active LLM to summarise everything *except* the most recent
   ``keep_recent`` turns into a single assistant message.
3. Save a checkpoint of the original log (so the user can recover).
4. Rewrite messages.jsonl as: [<summary turn>, *recent_turns].
5. Return token-savings stats.

Why server-side, not client-side
--------------------------------
The summary needs to be authoritative (the server is the single writer of
the JSONL). Doing it client-side would risk races between concurrent
streams and the rewrite. Doing it as a regular tool keeps the rewrite
inside the same lock domain as ``ConversationStore.append_message``.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool

logger = logging.getLogger(__name__)


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out: list[str] = []
        for b in content:
            if isinstance(b, dict):
                t = b.get("type")
                if t == "text":
                    out.append(str(b.get("text", "")))
                elif t == "tool_use":
                    nm = b.get("name", "")
                    inp = json.dumps(b.get("input", {}), ensure_ascii=False)
                    out.append(f"[tool_use {nm} {inp}]")
                elif t == "tool_result":
                    inner = b.get("content", "")
                    if isinstance(inner, list):
                        inner = " ".join(_extract_text(x) for x in inner)
                    out.append(f"[tool_result {str(inner)[:400]}]")
                elif t == "thinking":
                    out.append("[thinking elided]")
        return " ".join(out)
    return ""


class CompactConversationTool(BaseTool):
    name = "compact_conversation"
    description = (
        "Compress old turns of a conversation into a single summary message "
        "to free context budget. Keeps the most recent N turns verbatim. "
        "Saves a checkpoint of the original log first, so the operation "
        "is reversible."
    )
    input_schema = {
        "conv_id":     {"type": "string",  "required": True},
        "keep_recent": {"type": "integer", "required": False, "default": 4,
                        "description": "Most-recent turns to preserve verbatim (default 4)"},
        "provider":    {"type": "string",  "required": False,
                        "description": "LLM provider tag for the summarisation. Defaults to MIMO."},
        "max_tokens":  {"type": "integer", "required": False, "default": 1024,
                        "description": "Max tokens for the summary"},
    }

    def __init__(self, conv_store: Any, provider_registry: Any) -> None:
        # ConversationStore (harness.conversation_store)
        self.conv_store = conv_store
        # LLMProviderRegistry (harness.llm_provider) — used to call_blocking
        self.providers = provider_registry

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        conv_id = (payload.get("conv_id") or "").strip()
        if not conv_id:
            return ToolExecutionResult(
                tool_name=self.name, status="failed",
                error="Missing required param: conv_id",
            )
        keep_recent = max(0, int(payload.get("keep_recent") or 4))
        provider_tag = payload.get("provider") or "MIMO"
        max_tokens = int(payload.get("max_tokens") or 1024)

        meta = self.conv_store.get_meta(conv_id)
        if meta is None:
            return ToolExecutionResult(
                tool_name=self.name, status="failed",
                error=f"Conversation not found: {conv_id}",
            )

        messages: list[dict[str, Any]] = self.conv_store.read_messages(conv_id)
        total = len(messages)
        if total <= keep_recent + 1:
            return ToolExecutionResult(
                tool_name=self.name, status="skipped",
                output={
                    "conv_id": conv_id,
                    "reason": "Not enough history to compact",
                    "message_count": total,
                    "keep_recent": keep_recent,
                },
            )

        old_section = messages[: total - keep_recent]
        recent_section = messages[total - keep_recent :]

        # Save a recoverable checkpoint *before* mutating the log
        checkpoint_id: str | None = None
        try:
            checkpoint_id = self.conv_store.save_checkpoint(
                conv_id,
                f"pre-compact-{int(time.time())}",
                {"messages": messages, "meta": meta.as_dict()},
            )
        except Exception:  # noqa: BLE001
            logger.exception("checkpoint failed; proceeding (compact is reversible only via JSONL backup)")

        # Build the summarisation prompt
        flattened = []
        for m in old_section:
            role = m.get("role", "?")
            text = _extract_text(m.get("content", ""))
            if text:
                flattened.append(f"[{role}] {text}")
        joined = "\n".join(flattened)
        prompt_messages = [
            {
                "role": "user",
                "content": (
                    "Compress the following conversation log into a concise summary "
                    "preserving: (a) user goals, (b) decisions made, (c) tool results "
                    "actually used, (d) open threads. Use bullet points. Output the "
                    "summary text only — no preamble.\n\n"
                    + joined
                ),
            }
        ]

        # Run the summarisation through the LLM provider registry
        summary_text = ""
        if self.providers is None or not getattr(self.providers, "has_providers", False):
            return ToolExecutionResult(
                tool_name=self.name, status="failed",
                error="No LLM providers configured for summarisation",
            )

        try:
            # Prefer non-streaming call if available; fall back to draining stream.
            response = None
            if hasattr(self.providers, "call_blocking"):
                response = self.providers.call_blocking(
                    messages=prompt_messages,
                    tools=[],
                    system_prompt="You compress conversation history with maximum signal density.",
                    provider_tag=provider_tag,
                    max_tokens=max_tokens,
                )
                if isinstance(response, dict):
                    summary_text = response.get("text") or response.get("content") or ""
            if not summary_text:
                # Fallback: drain the streaming generator
                gen = self.providers.call_stream(
                    messages=prompt_messages,
                    tools=[],
                    system_prompt="You compress conversation history with maximum signal density.",
                    provider_tag=provider_tag,
                )
                if gen is not None:
                    parts: list[str] = []
                    for chunk in gen:
                        if chunk.get("type") == "text_delta":
                            parts.append(chunk.get("text", ""))
                    summary_text = "".join(parts).strip()
        except Exception as exc:  # noqa: BLE001
            logger.exception("compact summarisation failed")
            return ToolExecutionResult(
                tool_name=self.name, status="failed",
                error=f"Summarisation failed: {type(exc).__name__}: {exc}",
            )

        if not summary_text.strip():
            return ToolExecutionResult(
                tool_name=self.name, status="failed",
                error="LLM returned empty summary; aborting rewrite",
            )

        summary_message = {
            "role": "assistant",
            "content": [{
                "type": "text",
                "text": (
                    f"[Compacted {len(old_section)} earlier turns]\n\n"
                    f"{summary_text}"
                ),
            }],
        }
        new_log = [summary_message, *recent_section]

        # Atomic rewrite of the JSONL
        try:
            self.conv_store.replace_messages(conv_id, new_log)
        except AttributeError:
            # Fallback: clear-then-append. Acceptable because we hold a checkpoint.
            try:
                self.conv_store.clear_messages(conv_id)
            except Exception:  # noqa: BLE001
                logger.exception("clear_messages unavailable; cannot rewrite log")
                return ToolExecutionResult(
                    tool_name=self.name, status="failed",
                    error="ConversationStore lacks replace_messages/clear_messages",
                )
            for m in new_log:
                self.conv_store.append_message(conv_id, m)
        except Exception as exc:  # noqa: BLE001
            logger.exception("compact rewrite failed")
            return ToolExecutionResult(
                tool_name=self.name, status="failed",
                error=f"Rewrite failed: {type(exc).__name__}: {exc}",
            )

        # Reset calibration_ratio + token total since the log shape changed
        try:
            self.conv_store.update_meta(
                conv_id,
                message_count=len(new_log),
                total_tokens=0,
                calibration_ratio=1.0,
            )
        except Exception:  # noqa: BLE001
            logger.exception("post-compact meta update failed")

        return ToolExecutionResult(
            tool_name=self.name,
            status="success",
            output={
                "conv_id": conv_id,
                "messages_before": total,
                "messages_after": len(new_log),
                "compacted_turns": len(old_section),
                "kept_recent": len(recent_section),
                "summary_chars": len(summary_text),
                "checkpoint_id": checkpoint_id,
            },
        )
