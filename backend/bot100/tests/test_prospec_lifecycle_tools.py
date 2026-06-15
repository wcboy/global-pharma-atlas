"""Tests for ProSpec lifecycle tools.

These tests use a synthetic BOT100 home so project creation never writes to
the real ProSpec project tree.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_BOT100_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_BOT100_SRC) not in sys.path:
    sys.path.insert(0, str(_BOT100_SRC))

from bot100.harness.tools.config import ToolConfig  # noqa: E402
from bot100.harness.tools.prospec_lifecycle import ProspecCreateTool, ProspecResumeTool  # noqa: E402


@pytest.fixture
def tool_config(tmp_path: Path) -> ToolConfig:
    return ToolConfig(
        bot_root=str(tmp_path),
        data_dir=str(tmp_path / "data"),
        venv_python=sys.executable,
    )


def _write_pipeline(root: Path, expert: str, *, pre_create: bool) -> None:
    expert_dir = root / ".agents" / "skills" / "prospec" / "experts" / expert
    expert_dir.mkdir(parents=True)
    pipeline = {
        "expert": expert,
        "version": "test",
        "description": f"{expert} test pipeline",
        "methodology": "Test Method",
        "pre_create": {"enabled": pre_create, "agent": "E1_strategist"},
        "stages": [
            {
                "id": "S1_DESIGN",
                "name": "Design",
                "status": "pending",
                "passes": False,
                "depends_on": [],
                "gate_type": "user_approval",
                "deliverables": [{"file": "design.md"}],
            },
            {
                "id": "S2_ANALYSIS",
                "name": "Analysis",
                "status": "pending",
                "passes": False,
                "depends_on": ["S1_DESIGN"],
                "gate_type": "auto_advance",
                "deliverables": ["analysis.md"],
            },
        ],
    }
    (expert_dir / "pipeline.json").write_text(
        json.dumps(pipeline, ensure_ascii=False),
        encoding="utf-8",
    )


def test_prospec_create_blocks_when_pre_create_required(
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    _write_pipeline(tmp_path, "IEVBP", pre_create=True)

    result = ProspecCreateTool(tool_config).execute(
        {
            "research_question": "我要分析集采政策效果",
            "expert_id": "IEVBP",
        }
    )

    assert result.status == "failed"
    assert result.error == "pre_create_required"
    assert result.output["next_step"] == "run_pre_create_dialogue_before_project_creation"
    assert not (tmp_path / "projects").exists()


def test_prospec_create_writes_project_scaffold_after_pre_create(
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    _write_pipeline(tmp_path, "IEVBP", pre_create=True)

    result = ProspecCreateTool(tool_config).execute(
        {
            "research_question": "我要分析集采政策效果",
            "expert_id": "IEVBP",
            "project_slug": "vbp-test",
            "requirement_analysis": "# Requirement Analysis\n\nPolicy: VBP",
        }
    )

    assert result.status == "success", result.error
    project_dir = tmp_path / "projects" / "vbp-test"
    assert (project_dir / "spec.md").is_file()
    assert (project_dir / "harness.json").is_file()
    assert (project_dir / "handoff.md").is_file()
    assert (project_dir / "log.md").is_file()
    assert (project_dir / "data").is_dir()

    harness = json.loads((project_dir / "harness.json").read_text(encoding="utf-8"))
    assert harness["expert"] == "IEVBP"
    assert harness["pre_create_completed"] is True
    assert harness["gate_0"]["status"] == "pending_user_approval"
    assert harness["stages"][0]["passes"] is False
    assert result.output["next_step"] == "present_spec_and_wait_for_user_approval"


def test_prospec_resume_returns_next_executable_stage(
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    _write_pipeline(tmp_path, "HE_EVAL", pre_create=False)
    create = ProspecCreateTool(tool_config).execute(
        {
            "research_question": "做一个成本效果分析",
            "expert_id": "HE_EVAL",
            "project_slug": "he-eval-test",
        }
    )
    assert create.status == "success", create.error

    project_dir = tmp_path / "projects" / "he-eval-test"
    harness_path = project_dir / "harness.json"
    harness = json.loads(harness_path.read_text(encoding="utf-8"))
    harness["stages"][0]["status"] = "done"
    harness["stages"][0]["passes"] = True
    harness_path.write_text(json.dumps(harness, ensure_ascii=False), encoding="utf-8")
    (project_dir / "log.md").write_text("line1\nline2\nline3\n", encoding="utf-8")

    result = ProspecResumeTool(tool_config).execute(
        {"project": "he-eval-test", "log_tail_lines": 2}
    )

    assert result.status == "success"
    assert result.output["next_stage"]["id"] == "S2_ANALYSIS"
    assert result.output["progress"] == {"done": 1, "total": 2, "blocked": 0}
    assert result.output["deliverables_for_next_stage"] == [
        {"file": "analysis.md", "exists": False}
    ]
    assert result.output["log_tail"] == ["line2", "line3"]
