"""ProSpec lifecycle tools: create and resume harness-backed projects."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bot100.context_router import ContextRouter
from bot100.harness.models import ToolExecutionResult

from .base import BaseTool
from .config import ToolConfig


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _slugify(value: str, *, fallback: str) -> str:
    words = re.findall(r"[a-zA-Z0-9]+", value.lower())
    slug = "-".join(words[:8]).strip("-")
    if not slug:
        slug = fallback
    return slug[:80].strip("-") or fallback


def _read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object at {path}")
    return data


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _expert_pipeline_path(bot_root: str, expert_id: str) -> Path:
    return (
        Path(bot_root)
        / ".agents"
        / "skills"
        / "prospec"
        / "experts"
        / expert_id.upper()
        / "pipeline.json"
    )


def _load_pipeline(bot_root: str, expert_id: str) -> dict[str, Any]:
    path = _expert_pipeline_path(bot_root, expert_id)
    if not path.exists():
        raise FileNotFoundError(f"pipeline.json not found for expert={expert_id}: {path}")
    return _read_json(path)


def _project_roots(bot_root: str) -> list[Path]:
    return [Path(p) for p in ContextRouter.prospec_projects_search_roots(bot_root)]


def _project_dir_for_slug(bot_root: str, project_slug: str) -> Path | None:
    for root in _project_roots(bot_root):
        candidate = root / project_slug
        if (candidate / "harness.json").exists():
            return candidate
    return None


def _latest_project_dir(bot_root: str) -> Path | None:
    candidates: list[tuple[float, Path]] = []
    for root in _project_roots(bot_root):
        try:
            for child in root.iterdir():
                harness = child / "harness.json"
                if child.is_dir() and harness.exists():
                    candidates.append((harness.stat().st_mtime, child))
        except OSError:
            continue
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _stage_done(stage: dict[str, Any]) -> bool:
    status = str(stage.get("status", "")).lower()
    return bool(stage.get("passes")) or status in {"done", "completed"}


def _stage_blocked(stage: dict[str, Any]) -> bool:
    return str(stage.get("status", "")).lower() == "blocked_needs_human"


def _next_stage(stages: list[dict[str, Any]]) -> dict[str, Any] | None:
    by_id = {str(stage.get("id", "")): stage for stage in stages}
    for stage in stages:
        if _stage_done(stage):
            continue
        deps = stage.get("depends_on") or []
        if not isinstance(deps, list):
            deps = []
        deps_done = all(_stage_done(by_id.get(str(dep), {})) for dep in deps)
        if deps_done:
            return stage
    return None


def _deliverable_files(stage: dict[str, Any]) -> list[str]:
    files: list[str] = []
    for item in stage.get("deliverables") or []:
        if isinstance(item, dict) and item.get("file"):
            files.append(str(item["file"]))
        elif isinstance(item, str):
            files.append(item)
    return files


def _tail_lines(path: Path, limit: int) -> list[str]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return lines[-max(0, limit):]


def _render_spec(
    *,
    project_title: str,
    expert_id: str,
    methodology: str,
    research_question: str,
    requirement_analysis: str,
) -> str:
    created = _utc_now()
    pre_create_section = (
        requirement_analysis.strip()
        if requirement_analysis.strip()
        else "No pre-create requirement analysis was supplied."
    )
    return f"""# Research Spec: {project_title}

> Expert: {expert_id} | Method: {methodology} | Created: {created}

## Research Question

{research_question.strip()}

## Pre-Create Requirement Analysis

{pre_create_section}

## Scope Contract

- Planner must turn this scaffold into a complete research specification before execution.
- Gate 0 remains closed until the user approves the spec and stage list.
- Generator must execute one stage at a time and update `harness.json`, `handoff.md`, and `log.md`.
- Evaluator owns `passes` and `eval_score`; Generator must not mark its own work as passed.
"""


def _render_handoff(project_slug: str, first_stage: dict[str, Any] | None) -> str:
    stage_line = "None"
    if first_stage:
        stage_line = (
            f"{first_stage.get('id')}: {first_stage.get('name')} "
            f"- {first_stage.get('status', 'pending')}"
        )
    return f"""# Handoff - {project_slug}

Updated: {_utc_now()}

## Current Stage

{stage_line}

## Completed in This Session

- ProSpec project scaffold created.

## Remaining for Current Stage

- Present the spec and stage list to the user for Gate 0 approval.
- After approval, run `prospec_resume` and execute only the next available stage.

## Known Issues

- None recorded.

## Environment State

- Working Dir: {Path.cwd()}
- Project Dir: projects/{project_slug}

## Recommended Next Steps

1. Review `spec.md` with the user.
2. Confirm Gate 0 before starting Generator work.
3. Resume from `harness.json` after approval.
"""


class ProspecCreateTool(BaseTool):
    name = "prospec_create"
    description = (
        "Create a harness-backed ProSpec research project from an Expert pipeline. "
        "Enforces pre-create gating for Experts that require it."
    )
    input_schema = {
        "research_question": {"type": "string", "required": True},
        "expert_id": {"type": "string", "required": False},
        "project_slug": {"type": "string", "required": False},
        "project_title": {"type": "string", "required": False},
        "requirement_analysis": {"type": "string", "required": False},
        "pre_create_confirmed": {"type": "boolean", "required": False, "default": False},
        "force": {"type": "boolean", "required": False, "default": False},
    }

    def __init__(self, config: ToolConfig):
        self.config = config

    def _route_expert(self, research_question: str, requested: str) -> tuple[str | None, dict[str, Any]]:
        if requested:
            return requested.upper(), {"source": "explicit_payload", "confidence": 1.0}
        try:
            from bot100.intent_router import IntentRouter

            match = IntentRouter(bot_root=self.config.bot_root).match(research_question)
        except Exception as exc:  # noqa: BLE001
            return None, {"source": "intent_router_error", "error": str(exc)}
        if match.expert_id == "UNKNOWN":
            return None, {
                "source": "intent_router",
                "confidence": match.confidence,
                "matched_keywords": match.matched_keywords,
            }
        return match.expert_id.upper(), {
            "source": "intent_router",
            "confidence": match.confidence,
            "matched_keywords": match.matched_keywords,
            "matched_patterns": match.matched_patterns,
            "is_explicit": match.is_explicit,
        }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        research_question = str(payload.get("research_question") or "").strip()
        if not research_question:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error="Missing required param: research_question",
            )

        expert_id, route = self._route_expert(
            research_question,
            str(payload.get("expert_id") or "").strip(),
        )
        if not expert_id:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error="Unable to determine ProSpec expert for research_question",
                output={"route": route, "next_step": "ask_user_to_choose_expert"},
            )

        try:
            pipeline = _load_pipeline(self.config.bot_root, expert_id)
        except Exception as exc:  # noqa: BLE001
            return ToolExecutionResult(tool_name=self.name, status="failed", error=str(exc))

        pre_create = pipeline.get("pre_create") or {}
        requirement_analysis = str(payload.get("requirement_analysis") or "").strip()
        pre_create_confirmed = bool(payload.get("pre_create_confirmed", False))
        if pre_create.get("enabled") and not requirement_analysis and not pre_create_confirmed:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error="pre_create_required",
                output={
                    "expert": expert_id,
                    "route": route,
                    "pre_create": pre_create,
                    "next_step": "run_pre_create_dialogue_before_project_creation",
                },
            )

        now = _utc_now()
        title = str(payload.get("project_title") or research_question[:80]).strip()
        fallback_slug = f"{expert_id.lower()}-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}"
        project_slug = _slugify(
            str(payload.get("project_slug") or title),
            fallback=fallback_slug,
        )
        project_root = Path(self.config.bot_root) / "projects"
        project_dir = project_root / project_slug
        force = bool(payload.get("force", False))
        if project_dir.exists() and not force:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error=f"Project already exists: {project_slug}",
                output={"project_dir": str(project_dir), "hint": "Pass force=true to overwrite scaffold files."},
            )

        project_dir.mkdir(parents=True, exist_ok=True)
        (project_dir / "data").mkdir(exist_ok=True)

        harness = deepcopy(pipeline)
        harness.update({
            "project": project_slug,
            "project_title": title,
            "research_question": research_question,
            "created": now,
            "updated": now,
            "route": route,
            "gate_0": {
                "status": "pending_user_approval",
                "message": "Present spec.md and harness stages to the user before Generator execution.",
            },
            "pre_create_completed": bool(requirement_analysis or pre_create_confirmed),
        })
        for stage in harness.get("stages", []):
            stage.setdefault("status", "pending")
            stage.setdefault("passes", False)
            stage.setdefault("retry_count", 0)

        first_stage = _next_stage(harness.get("stages", []))
        _write_json(project_dir / "harness.json", harness)
        (project_dir / "spec.md").write_text(
            _render_spec(
                project_title=title,
                expert_id=expert_id,
                methodology=str(pipeline.get("methodology") or pipeline.get("description") or ""),
                research_question=research_question,
                requirement_analysis=requirement_analysis,
            ),
            encoding="utf-8",
        )
        if requirement_analysis:
            (project_dir / "requirement_analysis.md").write_text(
                requirement_analysis + "\n",
                encoding="utf-8",
            )
        (project_dir / "handoff.md").write_text(
            _render_handoff(project_slug, first_stage),
            encoding="utf-8",
        )
        (project_dir / "log.md").write_text(
            f"# Log - {project_slug}\n\n- {now}: ProSpec scaffold created for expert {expert_id}.\n",
            encoding="utf-8",
        )

        return ToolExecutionResult(
            tool_name=self.name,
            status="success",
            output={
                "project": project_slug,
                "expert": expert_id,
                "project_dir": str(project_dir),
                "files": ["spec.md", "harness.json", "handoff.md", "log.md", "data/"],
                "gate_0": harness["gate_0"],
                "next_stage": {
                    "id": first_stage.get("id"),
                    "name": first_stage.get("name"),
                    "gate_type": first_stage.get("gate_type"),
                } if first_stage else None,
                "next_step": "present_spec_and_wait_for_user_approval",
            },
        )


class ProspecResumeTool(BaseTool):
    name = "prospec_resume"
    description = (
        "Resume a ProSpec project by reading harness.json, handoff.md, and log.md, "
        "then returning the next executable stage and startup checklist."
    )
    input_schema = {
        "project": {"type": "string", "required": False},
        "log_tail_lines": {"type": "integer", "required": False, "default": 30},
    }

    def __init__(self, config: ToolConfig):
        self.config = config

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        project_slug = str(payload.get("project") or "").strip()
        project_dir = (
            _project_dir_for_slug(self.config.bot_root, project_slug)
            if project_slug
            else _latest_project_dir(self.config.bot_root)
        )
        if project_dir is None:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error=f"ProSpec project not found: {project_slug or '(latest)'}",
                output={"searched_roots": [str(p) for p in _project_roots(self.config.bot_root)]},
            )

        harness_path = project_dir / "harness.json"
        harness = _read_json(harness_path)
        stages = harness.get("stages") or []
        if not isinstance(stages, list):
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error="Invalid harness.json: stages must be a list",
                output={"harness_path": str(harness_path)},
            )

        blocked = [s for s in stages if _stage_blocked(s)]
        next_stage = _next_stage(stages)
        log_tail_limit = int(payload.get("log_tail_lines") or 30)
        handoff_path = project_dir / "handoff.md"
        handoff = (
            handoff_path.read_text(encoding="utf-8", errors="replace")[:8000]
            if handoff_path.exists()
            else ""
        )
        deliverables = []
        if next_stage:
            for file_name in _deliverable_files(next_stage):
                deliverables.append({
                    "file": file_name,
                    "exists": (project_dir / file_name).exists(),
                })

        done_count = sum(1 for stage in stages if _stage_done(stage))
        status = "blocked" if blocked and next_stage and _stage_blocked(next_stage) else "success"
        return ToolExecutionResult(
            tool_name=self.name,
            status=status,
            output={
                "project": harness.get("project") or project_dir.name,
                "expert": harness.get("expert"),
                "project_dir": str(project_dir),
                "harness_path": str(harness_path),
                "progress": {
                    "done": done_count,
                    "total": len(stages),
                    "blocked": len(blocked),
                },
                "next_stage": deepcopy(next_stage) if next_stage else None,
                "blocked_stages": [
                    {"id": s.get("id"), "name": s.get("name"), "retry_count": s.get("retry_count", 0)}
                    for s in blocked
                ],
                "deliverables_for_next_stage": deliverables,
                "handoff_excerpt": handoff,
                "log_tail": _tail_lines(project_dir / "log.md", log_tail_limit),
                "startup_checklist": [
                    f"pwd: {project_dir}",
                    "read harness.json and use the returned next_stage",
                    "read handoff.md before changing files",
                    f"tail log.md ({log_tail_limit} lines)",
                    "verify deliverables from previously passed stages exist",
                    "execute only one stage before review/evaluation",
                ],
                "recommended_next_action": (
                    "stop_and_ask_human_for_blocked_stage"
                    if blocked and next_stage and _stage_blocked(next_stage)
                    else "execute_next_stage_or_report_complete"
                ),
            },
        )
