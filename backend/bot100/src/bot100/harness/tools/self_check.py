"""SelfCheckTool — pipeline health check."""
from __future__ import annotations

import os
from typing import Any

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool
from .config import ToolConfig


class SelfCheckTool(BaseTool):
    name = "self_check"
    description = "Pipeline health check: critical imports, data dir writability, connector status."
    input_schema = {}

    def __init__(self, config: ToolConfig, tg_connector=None, feishu_connector=None):
        self.config = config
        self.tg = tg_connector
        self.feishu = feishu_connector

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        checks = {}

        # Check critical imports
        for module in ["pandas", "statsmodels", "pdfplumber", "requests",
                       "bs4", "matplotlib", "seaborn"]:
            try:
                __import__(module)
                checks[module] = "ok"
            except ImportError:
                checks[module] = "MISSING"

        # Check data dirs
        for subdir in ["raw_policies", "parsed", "reports", "scraped_pages"]:
            path = os.path.join(self.config.data_dir, subdir)
            os.makedirs(path, exist_ok=True)
            test_file = os.path.join(path, ".write_test")
            try:
                with open(test_file, "w") as f:
                    f.write("ok")
                os.remove(test_file)
                checks[f"data/{subdir}"] = "writable"
            except Exception as e:
                checks[f"data/{subdir}"] = f"NOT_WRITABLE: {e}"

        # Check connectors
        checks["telegram_configured"] = bool(self.tg and getattr(self.tg, "token", None))
        checks["feishu_configured"] = bool(self.feishu and getattr(self.feishu, "webhook_url", None))

        failed = [k for k, v in checks.items()
                  if isinstance(v, str) and ("MISSING" in v or "NOT_WRITABLE" in v)]

        return ToolExecutionResult(
            tool_name=self.name,
            status="success" if not failed else "partial",
            output={
                "health": "degraded" if failed else "healthy",
                "checks": checks,
                "failed": failed,
            },
        )
