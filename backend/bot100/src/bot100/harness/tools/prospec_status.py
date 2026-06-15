"""ProspecStatusTool — read harness.json and return stage summary."""
from __future__ import annotations

import json
import os
from typing import Any

from bot100.context_router import ContextRouter
from bot100.harness.models import ToolExecutionResult

from .base import BaseTool
from .config import ToolConfig


class ProspecStatusTool(BaseTool):
    name = "prospec_status"
    description = "Read harness.json for a ProSpec project and return progress summary."
    input_schema = {
        "project": {"type": "string", "required": False},
    }

    def __init__(self, config: ToolConfig):
        self.config = config

    def _pick_latest_harness(self) -> str | None:
        """Return path to harness.json for the most recently modified project."""
        candidates: list[tuple[float, str]] = []
        for base in ContextRouter.prospec_projects_search_roots(self.config.bot_root):
            try:
                for name in os.listdir(base):
                    proj_dir = os.path.join(base, name)
                    if not os.path.isdir(proj_dir):
                        continue
                    hp = os.path.join(proj_dir, "harness.json")
                    if os.path.exists(hp):
                        candidates.append((os.path.getmtime(hp), hp))
            except OSError:
                continue
        if not candidates:
            return None
        candidates.sort(key=lambda x: x[0], reverse=True)
        return candidates[0][1]

    def _harness_path_for_slug(self, project_slug: str) -> str | None:
        for base in ContextRouter.prospec_projects_search_roots(self.config.bot_root):
            hp = os.path.join(base, project_slug, "harness.json")
            if os.path.exists(hp):
                return hp
        return None

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        project_slug = (payload.get("project") or "").strip()

        if project_slug:
            harness_path = self._harness_path_for_slug(project_slug)
        else:
            roots = ContextRouter.prospec_projects_search_roots(self.config.bot_root)
            if not roots:
                return ToolExecutionResult(
                    tool_name=self.name, status="success",
                    output={"status": "no_projects", "message": "No ProSpec projects directories found."},
                )
            harness_path = self._pick_latest_harness()

        if not harness_path or not os.path.exists(harness_path):
            tried = ContextRouter.prospec_projects_search_roots(self.config.bot_root)
            return ToolExecutionResult(
                tool_name=self.name, status="failed",
                error=f"harness.json not found for project={project_slug!r} (searched: {tried})",
            )

        with open(harness_path, encoding="utf-8") as f:
            harness = json.load(f)

        stages_summary = []
        for s in harness.get("stages", []):
            stages_summary.append({
                "id": s["id"],
                "name": s["name"],
                "status": s["status"],
                "passes": s["passes"],
                "retry_count": s.get("retry_count", 0),
                "max_retries": s.get("max_retries", 3),
            })

        return ToolExecutionResult(
            tool_name=self.name, status="success",
            output={
                "expert": harness.get("expert"),
                "harness_path": harness_path,
                "stages": stages_summary,
            },
        )
