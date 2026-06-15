"""EscalateTool — ProSpec Circuit Breaker escalation through all channels."""
from __future__ import annotations

from typing import Any

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool


class EscalateTool(BaseTool):
    name = "circuit_breaker_escalate"
    description = "Emergency escalation through all configured notification channels."
    input_schema = {
        "message": {"type": "string", "required": True},
        "severity": {"type": "string", "required": False, "default": "critical"},
    }

    def __init__(self, notifier):
        self.notifier = notifier

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        message = payload.get("message", "Unknown escalation")
        severity = payload.get("severity", "critical")
        result = self.notifier.escalate(message, severity)
        return ToolExecutionResult(
            tool_name=self.name, status="success",
            output={"status": "escalated", "channels": result},
        )
