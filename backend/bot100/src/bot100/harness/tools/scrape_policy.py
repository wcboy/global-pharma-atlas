"""Compatibility alias for the canonical policy scrape profile."""
from __future__ import annotations

from typing import Any

from bot100.harness.models import ToolExecutionResult

from .config import ToolConfig
from .scrape import ScrapeTool


class ScrapePolicyTool(ScrapeTool):
    name = "scrape_policy"
    description = (
        "Compatibility alias for scrape with profile=policy. Scrapes policy "
        "documents with keyword validation, artifacts, and checkpoints."
    )
    input_schema = {
        "url":        {"type": "string",  "required": True},
        "output_dir": {"type": "string",  "required": False},
        "force":      {"type": "boolean", "required": False, "default": False},
        "keywords":   {
            "type": "array",
            "items": {"type": "string"},
            "required": False,
        },
    }
    default_profile = "policy"

    def __init__(self, config: ToolConfig):
        super().__init__(config)

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        delegated_payload = dict(payload)
        delegated_payload["profile"] = "policy"
        return super().execute(delegated_payload, context=context)
