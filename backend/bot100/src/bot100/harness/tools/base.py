"""BaseTool ABC — every BOT100 capability implements this interface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from bot100.harness.models import ToolExecutionResult


class BaseTool(ABC):
    """
    Subclasses MUST set:
        name: str           — unique identifier (e.g. "scrape_policy")
        description: str    — human-readable purpose
        input_schema: dict  — param definitions for validation + LLM injection

    Subclasses MUST implement:
        execute(payload, context) -> ToolExecutionResult
    """
    name: str
    description: str
    input_schema: dict[str, Any] = {}

    @abstractmethod
    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        ...
