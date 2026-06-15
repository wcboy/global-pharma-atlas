"""BroadcastTool — send findings through configured channels."""
from __future__ import annotations

from typing import Any

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool


class BroadcastTool(BaseTool):
    name = "broadcast_findings"
    description = "Broadcast findings through Telegram, Feishu, and/or XHS channels."
    input_schema = {
        "text": {"type": "string", "required": True},
        "channels": {"type": "array", "items": {"type": "string"}, "required": False, "default": ["telegram", "feishu"]},
        "chat_id": {"type": "string", "required": False},
        "title": {"type": "string", "required": False},
        "images": {"type": "array", "items": {"type": "string"}, "required": False},
    }

    def __init__(self, tg_connector, feishu_connector, xhs_connector):
        self.tg = tg_connector
        self.feishu = feishu_connector
        self.xhs = xhs_connector

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        text = payload.get("text", "Default finding report")
        channels = payload.get("channels", ["telegram", "feishu"])
        broadcasted = []

        if "telegram" in channels:
            result = self.tg.send_message(
                text=text, chat_id=payload.get("chat_id", ""),
            )
            if result.get("ok"):
                broadcasted.append("telegram")

        if "feishu" in channels:
            result = self.feishu.send_notification(text=text)
            if result.get("ok"):
                broadcasted.append("feishu")

        if "xhs" in channels:
            result = self.xhs.publish_note(
                title=payload.get("title", "科研政策洞察"),
                content=text,
                images=payload.get("images", []),
            )
            if result.get("ok"):
                broadcasted.append("xhs_draft")

        return ToolExecutionResult(
            tool_name=self.name, status="success",
            output={"broadcasted_to": broadcasted},
        )
