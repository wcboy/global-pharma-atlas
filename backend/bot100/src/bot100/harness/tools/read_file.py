"""ReadFileTool — read files from data/ via secure DataStorage."""
from __future__ import annotations

import json
import os
import sys
from typing import Any

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool
from .config import ToolConfig


class ReadFileTool(BaseTool):
    name = "read_file"
    description = "Read a JSON file from the data/ directory using secure I/O."
    input_schema = {
        "filename": {"type": "string", "required": True},
        "max_chars": {"type": "integer"},
    }

    def __init__(self, config: ToolConfig):
        self.config = config

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        filename = payload.get("filename")
        if not filename:
            return ToolExecutionResult(tool_name=self.name, status="failed", error="Missing required param: filename")

        # Ensure src/ is importable for tools_io
        src_dir = os.path.join(self.config.bot_root, "src")
        if src_dir not in sys.path:
            sys.path.insert(0, src_dir)

        from bot100.tools_io import DataStorage
        try:
            max_chars = int(payload.get("max_chars") or 12000)
        except (TypeError, ValueError):
            max_chars = 12000
        max_chars = max(1000, min(max_chars, 50000))

        data = DataStorage.read_json(filename)
        content = json.dumps(data, ensure_ascii=False, indent=2)
        truncated = len(content) > max_chars
        return ToolExecutionResult(
            tool_name=self.name, status="success",
            output={
                "filename": filename,
                "type": type(data).__name__,
                "size": len(data) if isinstance(data, (list, dict)) else None,
                "content": content[:max_chars] if truncated else content,
                "truncated": truncated,
                "max_chars": max_chars,
            },
        )
