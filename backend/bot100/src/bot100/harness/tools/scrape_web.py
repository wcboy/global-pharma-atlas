"""Compatibility alias for the canonical web scrape profile."""
from __future__ import annotations

from typing import Any

from bot100.harness.models import ToolExecutionResult

from .config import ToolConfig
from .scrape import ScrapeTool


class ScrapeWebTool(ScrapeTool):
    name = "scrape_web"
    description = (
        "Compatibility alias for scrape with profile=web. General web scraping "
        "with URL deduplication, incremental checkpoints, and tiered fetch."
    )
    input_schema = {
        "url":        {"type": "string",  "required": True},
        "method":     {"type": "string",  "required": False, "default": "fetcher"},
        "output_dir": {"type": "string",  "required": False},
        "force":      {"type": "boolean", "required": False, "default": False},
    }
    default_profile = "web"

    def __init__(self, config: ToolConfig):
        super().__init__(config)

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        delegated_payload = dict(payload)
        delegated_payload["profile"] = "web"
        return super().execute(delegated_payload, context=context)
