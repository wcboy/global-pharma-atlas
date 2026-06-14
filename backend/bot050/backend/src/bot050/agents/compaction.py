"""Auto-compact summarization (Slice G.2).

When a session's most recent turn ate more than the configured
`agent_compact_threshold_tokens` of input, the runner asks the same
gateway to summarise everything except the last `KEEP_RECENT` messages
into a single text blob, inserts that blob as a synthetic assistant
message, and marks the older rows as superseded.

Subsequent prompt assembly (the runner's `_build_wire_messages`) and
the API history endpoint both filter out superseded rows, so the next
turn's input fits comfortably under the threshold again.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from bot050.agents.events import TextDeltaEvent

if TYPE_CHECKING:
    from bot050.agents.client import AgentClient
    from bot050.persistence.models import AgentMessage


# Number of MOST-RECENT messages to keep verbatim. Older messages get
# rolled into the summary. 6 ≈ last 3 user/assistant pairs, which is
# enough context for the model to pick up the conversation thread.
KEEP_RECENT = 6


COMPACT_SYSTEM_PROMPT = (
    "你是会话摘要助手。下面是一段用户与图谱编辑助手之间的对话历史。"
    "请用中文（不超过 500 字）总结其中：\n"
    "1. 用户当前关注的政策/场景与目标；\n"
    "2. 已经讨论过的关键事实、实体名称、关系判断；\n"
    "3. 已经进行或确认过的图谱编辑（add / update / delete 草稿）；\n"
    "4. 任何后续对话需要保留的上下文。\n\n"
    "只输出摘要正文,不要前置任何标签或解释。"
)


def serialize_messages_for_summary(messages: list[AgentMessage]) -> str:
    """Render a message batch as a plain-text transcript.

    Tool-use blocks become "[工具调用 name(args)]" lines and tool_result
    blocks become "[工具结果 ...]" lines so the summarizer sees the
    shape of past actions without parsing JSON itself."""
    lines: list[str] = []
    for msg in messages:
        role = "用户" if msg.role.value == "user" else "助手"
        for block in msg.content:
            t = block.get("type")
            if t == "text":
                lines.append(f"{role}: {block.get('text', '')}")
            elif t == "tool_use":
                name = block.get("name", "?")
                args = json.dumps(block.get("input", {}), ensure_ascii=False)
                lines.append(f"[工具调用 {name}({args})]")
            elif t == "tool_result":
                content = block.get("content", "")
                if isinstance(content, list):
                    content = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
                lines.append(f"[工具结果 {content}]")
    return "\n".join(lines)


async def summarize_messages(client: AgentClient, messages: list[AgentMessage]) -> str:
    """Call the gateway with a no-tools text-only request to produce a
    compact summary. Returns "" if the gateway sends no text deltas
    (defensive — the caller treats empty as 'compact failed, skip')."""
    transcript = serialize_messages_for_summary(messages)
    summary = ""
    user_msg: dict[str, Any] = {
        "role": "user",
        "content": [{"type": "text", "text": transcript}],
    }
    async for event in client.chat_with_tools(
        messages=[user_msg],
        tools=[],
        system=COMPACT_SYSTEM_PROMPT,
        max_tokens=2048,
    ):
        if isinstance(event, TextDeltaEvent):
            summary += event.text
    return summary.strip()
