"""KairosDreamTool — trigger memory consolidation via KairosDaemon."""
from __future__ import annotations

import os
import sys
from typing import Any

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool
from .config import ToolConfig


class KairosDreamTool(BaseTool):
    name = "trigger_kairos_dream"
    description = "Trigger the Kairos autoDream memory consolidation process."
    input_schema = {}

    def __init__(self, config: ToolConfig):
        self.config = config

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        # Ensure src/ is importable for kairos_daemon
        src_dir = os.path.join(self.config.bot_root, "src")
        if src_dir not in sys.path:
            sys.path.insert(0, src_dir)

        from bot100.kairos_daemon import KairosDaemon
        daemon = KairosDaemon(self.config.bot_root)
        result = daemon.trigger_dream()

        if result["status"] == "skipped":
            return ToolExecutionResult(
                tool_name=self.name, status="success",
                output={"message": "No new raw logs to consolidate."},
            )

        return ToolExecutionResult(
            tool_name=self.name, status="success",
            output={
                "message": f"Compiled proposed dream from {result['files_processed']} files.",
                "proposal": result["proposal_path"],
            },
        )
