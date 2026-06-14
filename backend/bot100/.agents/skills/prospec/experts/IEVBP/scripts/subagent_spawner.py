#!/usr/bin/env python3
"""
Subagent Spawner — E2/E5 True Fission Execution
================================================

Spawns E2 Collector and E5 Supervisor as independent subagents
via Claude Code's Agent tool (sessions_spawn).

Usage:
    from subagent_spawner import spawn_e2_collector, spawn_e5_supervisor

    # Spawn E2 for batch processing
    session_id = spawn_e2_collector(
        batch_id=1,
        provinces=["北京", "天津", "河北"],
        context={"scope_report_path": "..."}
    )

    # Spawn E5 for post-review
    session_id = spawn_e5_supervisor(
        mode="post_review",
        stage_id="S1_SCRAPING",
        context={"deliverables": [...]}
    )
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("subagent_spawner")


def load_template(template_name: str) -> str:
    """
    Load a spawn template from the templates directory.

    Args:
        template_name: Template filename (e.g., "e2_spawn.md")

    Returns:
        Template content string
    """
    template_path = Path(__file__).parent / "templates" / template_name

    if not template_path.exists():
        raise FileNotFoundError(f"Template not found: {template_path}")

    return template_path.read_text(encoding="utf-8")


def load_file(file_path: str) -> str:
    """
    Load a file's content.

    Args:
        file_path: Path to the file

    Returns:
        File content string
    """
    path = Path(file_path)
    if not path.exists():
        logger.warning(f"File not found: {file_path}")
        return ""

    return path.read_text(encoding="utf-8")


def spawn_e2_collector(
    batch_id: int,
    provinces: List[str],
    context: Dict[str, Any],
) -> str:
    """
    Spawn E2 Collector as an independent subagent.

    This function prepares the spawn prompt for E2 and would
    typically be called via Claude Code's Agent tool.

    Args:
        batch_id: Batch number (1-6)
        provinces: List of province names to process
        context: Additional context including:
            - scope_report_path: Path to E1's scope report
            - output_directory: Where to write outputs
            - cleaning_playbook_path: Path to cleaning playbook
            - decision_functions_path: Path to decision functions

    Returns:
        Session ID for tracking (placeholder - actual spawn via Agent tool)
    """
    logger.info(f"Preparing E2 spawn for batch {batch_id}: {len(provinces)} provinces")

    # Load template
    template = load_template("e2_spawn.md")

    # Load knowledge files
    expert_dir = Path(__file__).parent
    knowledge_dir = expert_dir / "knowledge"

    cleaning_playbook = load_file(knowledge_dir / "cleaning_playbook.md")

    # Get decision functions docstring
    decision_functions_path = expert_dir / "scripts" / "decision_functions.py"
    decision_functions_doc = ""
    if Path(decision_functions_path).exists():
        content = load_file(decision_functions_path)
        # Extract docstring
        if '"""' in content:
            start = content.find('"""') + 3
            end = content.find('"""', start)
            decision_functions_doc = content[start:end].strip()

    # Format prompt
    prompt = template.format(
        batch_id=batch_id,
        province_list=", ".join(provinces),
        scope_report_path=context.get("scope_report_path", ""),
        output_directory=context.get("output_directory", ""),
        cleaning_playbook_content=cleaning_playbook[:5000] if cleaning_playbook else "Not available",
        decision_functions_docstring=decision_functions_doc[:3000] if decision_functions_doc else "Not available",
    )

    # In actual implementation, this would call:
    # return sessions_spawn(task=prompt, agent_type="general-purpose")

    # For now, return a placeholder session ID
    session_id = f"e2-batch-{batch_id}-{hash(tuple(provinces)) % 10000:04d}"

    logger.info(f"E2 spawn prepared: {session_id}")
    logger.debug(f"Prompt length: {len(prompt)} chars")

    return session_id


def spawn_e5_supervisor(
    mode: str,
    stage_id: str,
    context: Dict[str, Any],
) -> str:
    """
    Spawn E5 Supervisor as an independent subagent.

    This function prepares the spawn prompt for E5 and would
    typically be called via Claude Code's Agent tool.

    Args:
        mode: Intervention mode - "pre_brief", "mid_check", or "post_review"
        stage_id: Stage being supervised (e.g., "S1_SCRAPING")
        context: Additional context including:
            - council_owner: Sub-expert responsible for the stage
            - deliverables: List of deliverable files
            - criteria_json: Evaluation criteria

    Returns:
        Session ID for tracking (placeholder - actual spawn via Agent tool)
    """
    logger.info(f"Preparing E5 spawn: {mode} for {stage_id}")

    # Validate mode
    valid_modes = ["pre_brief", "mid_check", "post_review"]
    if mode not in valid_modes:
        raise ValueError(f"Invalid mode: {mode}. Must be one of {valid_modes}")

    # Load template
    template = load_template("e5_spawn.md")

    # Load knowledge files
    expert_dir = Path(__file__).parent
    knowledge_dir = expert_dir / "knowledge"

    learnings = load_file(knowledge_dir / "LEARNINGS.md")
    errors = load_file(knowledge_dir / "ERRORS.md")
    failure_logs = load_file(knowledge_dir / "failure_logs.json")
    cleaning_playbook = load_file(knowledge_dir / "cleaning_playbook.md")

    # Format knowledge content (truncate if too long)
    max_knowledge_chars = 8000

    def truncate(content: str, max_len: int = max_knowledge_chars) -> str:
        if len(content) > max_len:
            return content[:max_len] + "\n\n[... truncated ...]"
        return content

    # Load criteria.json for the stage
    criteria_path = expert_dir / "criteria.json"
    criteria_json = "{}"
    if Path(criteria_path).exists():
        try:
            criteria_data = json.loads(load_file(criteria_path))
            # Filter to relevant stage
            criteria_json = json.dumps(criteria_data, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.warning(f"Failed to load criteria.json: {e}")

    # Format prompt
    prompt = template.format(
        intervention_mode=mode,
        stage_id=stage_id,
        council_owner=context.get("council_owner", "unknown"),
        learnings_md_content=truncate(learnings) if learnings else "No learnings available",
        errors_md_content=truncate(errors) if errors else "No errors documented",
        failure_logs_json_content=truncate(failure_logs) if failure_logs else "[]",
        cleaning_playbook_md_content=truncate(cleaning_playbook) if cleaning_playbook else "No playbook available",
        deliverables_or_data_profile=json.dumps(context.get("deliverables", []), indent=2),
        criteria_json_for_stage=criteria_json[:3000],
    )

    # In actual implementation, this would call:
    # return sessions_spawn(task=prompt, agent_type="general-purpose")

    # For now, return a placeholder session ID
    session_id = f"e5-{mode}-{stage_id}-{hash(mode + stage_id) % 10000:04d}"

    logger.info(f"E5 spawn prepared: {session_id}")
    logger.debug(f"Prompt length: {len(prompt)} chars")

    return session_id


def spawn_e5_midcheck(
    batch_id: int,
    batch_results: List[Dict[str, Any]],
) -> str:
    """
    Spawn E5 for mid-check after a batch completes.

    Convenience wrapper for mid_check mode.

    Args:
        batch_id: Batch number
        batch_results: Results from the batch processing

    Returns:
        Session ID for tracking
    """
    return spawn_e5_supervisor(
        mode="mid_check",
        stage_id=f"batch-{batch_id}",
        context={
            "council_owner": "E2_collector",
            "deliverables": batch_results,
        }
    )


def spawn_e5_postreview(
    stage_id: str,
    stage_deliverables: List[Dict[str, Any]],
    criteria: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Spawn E5 for post-review after a stage completes.

    Convenience wrapper for post_review mode.

    Args:
        stage_id: Stage identifier
        stage_deliverables: Deliverables from the stage
        criteria: Optional evaluation criteria

    Returns:
        Session ID for tracking
    """
    return spawn_e5_supervisor(
        mode="post_review",
        stage_id=stage_id,
        context={
            "council_owner": _get_council_owner(stage_id),
            "deliverables": stage_deliverables,
            "criteria_json": criteria or {},
        }
    )


def _get_council_owner(stage_id: str) -> str:
    """Get the council owner for a stage."""
    # From pipeline.json
    stage_owners = {
        "S0_SCOPE_CONFIRMATION": "E1_strategist",
        "S1_SCRAPING": "E2_collector",
        "S2_CLEANING": "E2_collector",
        "S3_LLM_EXTRACTION": "E2_collector",
        "S4_DATABASE_CONSTRUCTION": "E3_data_architect",
        "S5_ITS_MODELING": "E4_analyst",
        "S6_VISUALIZATION": "E4_analyst",
        "S7_REPORT": "E4_analyst",
    }
    return stage_owners.get(stage_id, "unknown")


# CLI interface
def main():
    """CLI entry point for testing."""
    import argparse

    parser = argparse.ArgumentParser(description="Subagent Spawner")
    parser.add_argument("--test-e2", action="store_true", help="Test E2 spawn")
    parser.add_argument("--test-e5", action="store_true", help="Test E5 spawn")
    parser.add_argument("--batch", type=int, default=1, help="Batch ID for E2 test")
    parser.add_argument("--stage", default="S1_SCRAPING", help="Stage ID for E5 test")
    parser.add_argument("--mode", default="post_review", help="E5 mode")

    args = parser.parse_args()

    if args.test_e2:
        session_id = spawn_e2_collector(
            batch_id=args.batch,
            provinces=["北京", "天津", "河北"],
            context={
                "scope_report_path": "scope_report.md",
                "output_directory": "data/",
            }
        )
        print(f"E2 Session ID: {session_id}")

    if args.test_e5:
        session_id = spawn_e5_supervisor(
            mode=args.mode,
            stage_id=args.stage,
            context={
                "council_owner": _get_council_owner(args.stage),
                "deliverables": [{"file": "test.json", "description": "Test file"}],
            }
        )
        print(f"E5 Session ID: {session_id}")

    if not (args.test_e2 or args.test_e5):
        parser.print_help()


if __name__ == "__main__":
    main()
