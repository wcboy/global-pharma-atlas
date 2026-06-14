#!/usr/bin/env python3
"""
nano_specter Criteria Generator
================================

Generates specter-criteria.md from E5 quality gate scripts and pipeline.json.

This module transforms:
- E5 check scripts → Specter criteria table
- knowledge/ entries → Expected patterns
- pipeline.json deliverables → Output validation rules
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger("nanospecter")


def generate_criteria_from_e5(
    expert_id: str,
    e5_config: dict[str, Any],
    knowledge_path: Path | None = None,
) -> dict[str, Any]:
    """
    Generate specter-criteria.md content from E5's quality gate scripts.

    Args:
        expert_id: Expert identifier (e.g., "IEVBP")
        e5_config: E5 configuration dict from pipeline.json
        knowledge_path: Path to knowledge/ directory

    Returns:
        Dict with 'milestones', 'interrupt_rules', 'knowledge_refs'
    """
    criteria = {
        "milestones": {},
        "interrupt_rules": _default_interrupt_rules(),
        "knowledge_refs": [],
    }

    # Extract stages from E5 config
    stages = e5_config.get("stages", [])
    for stage in stages:
        stage_id = stage.get("id", "")
        if not stage_id:
            continue

        # Generate milestones for each stage
        stage_milestones = _generate_stage_milestones(stage)
        criteria["milestones"][stage_id] = stage_milestones

    # Load knowledge references
    if knowledge_path and knowledge_path.exists():
        criteria["knowledge_refs"] = _load_knowledge_refs(knowledge_path)

    return criteria


def generate_criteria_from_pipeline(
    pipeline: dict[str, Any],
) -> dict[str, Any]:
    """
    Generate criteria from pipeline.json stage definitions.

    For each stage:
    - deliverables → File existence checks
    - criteria.json → Quality thresholds
    - supervisor_hooks → Milestone checkpoints

    Args:
        pipeline: Pipeline configuration dict

    Returns:
        Dict with 'milestones', 'interrupt_rules', 'knowledge_refs'
    """
    criteria = {
        "milestones": {},
        "interrupt_rules": _default_interrupt_rules(),
        "knowledge_refs": [],
    }

    stages = pipeline.get("stages", [])
    for stage in stages:
        stage_id = stage.get("id", "")
        stage_name = stage.get("name", stage_id)
        stage.get("council_owner", "")
        deliverables = stage.get("deliverables", [])
        stage.get("supervisor_hooks", {})

        if not stage_id:
            continue

        milestones = []

        # Milestone 1: Stage started
        milestones.append({
            "id": f"{stage_id}-M1",
            "check": f"{stage_name} started",
            "method": "harness.json status",
            "threshold": "in_progress",
        })

        # Milestone 2: Deliverables generated
        for i, deliverable in enumerate(deliverables):
            file_pattern = deliverable.get("file", "")
            description = deliverable.get("description", "")

            milestones.append({
                "id": f"{stage_id}-M{i+2}",
                "check": f"Deliverable: {description}",
                "method": f"test -f {file_pattern}",
                "threshold": "exists",
            })

        # Milestone 3: Stage complete
        milestones.append({
            "id": f"{stage_id}-M{len(deliverables)+2}",
            "check": f"{stage_name} complete",
            "method": "harness.json status",
            "threshold": "completed",
        })

        criteria["milestones"][stage_id] = milestones

    return criteria


def generate_criteria_markdown(
    criteria: dict[str, Any],
    expert_id: str,
    output_path: Path | None = None,
) -> str:
    """
    Generate specter-criteria.md markdown content.

    Args:
        criteria: Criteria dict from generate_criteria_from_*
        expert_id: Expert identifier
        output_path: Optional path to write the file

    Returns:
        Markdown content string
    """
    lines = [
        f"# Specter Criteria — {expert_id} Expert",
        "",
        "> Auto-generated from E5 quality gates + pipeline.json",
        "> Can be manually extended with expert-specific rules",
        "",
    ]

    # Generate milestone tables for each stage
    for stage_id, milestones in criteria.get("milestones", {}).items():
        lines.extend([
            f"## {stage_id} Milestones",
            "",
            "| ID | Check | Method | Threshold |",
            "|----|-------|--------|-----------|",
        ])

        for m in milestones:
            lines.append(
                f"| {m.get('id', '')} | {m.get('check', '')} | "
                f"{m.get('method', '')} | {m.get('threshold', '')} |"
            )

        lines.append("")

    # Add interrupt rules
    lines.extend([
        "## Interrupt Rules",
        "",
        "| Suspicion Level | Action |",
        "|-----------------|--------|",
    ])

    for level, rule in criteria.get("interrupt_rules", {}).items():
        action = rule.get("action", "continue")
        lines.append(f"| {level} | {action} |")

    lines.append("")

    # Add knowledge references
    knowledge_refs = criteria.get("knowledge_refs", [])
    if knowledge_refs:
        lines.extend([
            "## Knowledge References",
            "",
        ])
        for ref in knowledge_refs:
            lines.append(f"- [{ref.get('id', '')}] {ref.get('title', '')}")

        lines.append("")

    content = "\n".join(lines)

    # Write to file if path provided
    if output_path:
        output_path.write_text(content, encoding="utf-8")
        logger.info(f"Generated criteria: {output_path}")

    return content


def _default_interrupt_rules() -> dict[str, dict[str, str]]:
    """Default interrupt rules based on suspicion levels."""
    return {
        "0-5": {"action": "continue", "log": "warnings"},
        "6-9": {"action": "pause", "request": "E5_review"},
        "10-14": {"action": "soft_interrupt", "block": "stage"},
        "15": {"action": "hard_interrupt", "escalate": "human"},
    }


def _generate_stage_milestones(stage: dict[str, Any]) -> list[dict[str, str]]:
    """Generate milestones for a single stage."""
    milestones = []
    stage_id = stage.get("id", "unknown")
    deliverables = stage.get("deliverables", [])

    # Stage start milestone
    milestones.append({
        "id": f"{stage_id}-M1",
        "check": "Stage started",
        "method": "harness.json status",
        "threshold": "in_progress",
    })

    # Deliverable milestones
    for i, deliverable in enumerate(deliverables):
        file_path = deliverable.get("file", "")
        description = deliverable.get("description", "")

        # Determine check method based on file type
        if file_path.endswith(".json"):
            method = "json.loads()"
        elif file_path.endswith(".md"):
            method = "validate_md_content()"
        elif file_path.endswith(".csv"):
            method = "test -f"
        else:
            method = "test -f"

        milestones.append({
            "id": f"{stage_id}-M{i+2}",
            "check": f"Deliverable: {description[:50]}",
            "method": method,
            "threshold": file_path,
        })

    # Stage complete milestone
    milestones.append({
        "id": f"{stage_id}-M{len(deliverables)+2}",
        "check": "Stage complete",
        "method": "harness.json status",
        "threshold": "completed",
    })

    return milestones


def _load_knowledge_refs(knowledge_path: Path) -> list[dict[str, str]]:
    """Load knowledge references from knowledge/ directory."""
    refs = []

    # Load from ERRORS.md
    errors_path = knowledge_path / "ERRORS.md"
    if errors_path.exists():
        refs.extend(_parse_knowledge_file(errors_path, "error"))

    # Load from LEARNINGS.md
    learnings_path = knowledge_path / "LEARNINGS.md"
    if learnings_path.exists():
        refs.extend(_parse_knowledge_file(learnings_path, "learning"))

    return refs


def _parse_knowledge_file(
    file_path: Path,
    category: str,
) -> list[dict[str, str]]:
    """Parse a knowledge file for references."""
    refs = []
    content = file_path.read_text(encoding="utf-8")

    import re
    # Match patterns like ERR-001 or LRN-001
    pattern = r"(ERR-\d+|LRN-\d+|F\d+)"
    matches = re.findall(pattern, content)

    for match in set(matches):
        # Try to extract title from the line
        for line in content.split("\n"):
            if match in line:
                # Extract title (simplified)
                title = line.replace(match, "").strip(" *-:")
                if title:
                    refs.append({
                        "id": match,
                        "category": category,
                        "title": title[:100],
                    })
                break

    return refs


# Stage-specific criteria generators

def generate_ievbp_s1_criteria() -> dict[str, Any]:
    """Generate S1_SCRAPING specific criteria for IEVBP."""
    return {
        "milestones": {
            "S1_SCRAPING": [
                {
                    "id": "S1-M1",
                    "check": "Batch started",
                    "method": "harness.json status",
                    "threshold": "in_progress",
                },
                {
                    "id": "S1-M2",
                    "check": "Province files created",
                    "method": "test -f data/raw/{prov}/{prov}.md",
                    "threshold": "≥80% provinces",
                },
                {
                    "id": "S1-M3",
                    "check": "Content validated",
                    "method": "validate_md_content()",
                    "threshold": "All files ≥200B",
                },
                {
                    "id": "S1-M4",
                    "check": "No poison words",
                    "method": "grep check",
                    "threshold": "0 occurrences",
                },
                {
                    "id": "S1-M5",
                    "check": "Batch complete",
                    "method": "scrape_progress.json",
                    "threshold": "completed/needs_manual_review",
                },
            ]
        },
        "knowledge_refs": [
            {"id": "ERR-001", "title": "Empty file detection"},
            {"id": "ERR-005", "title": "File size threshold"},
            {"id": "F007", "title": "OCR fallback needed"},
        ],
    }


def generate_ievbp_s3_criteria() -> dict[str, Any]:
    """Generate S3_LLM_EXTRACTION specific criteria for IEVBP."""
    return {
        "milestones": {
            "S3_LLM_EXTRACTION": [
                {
                    "id": "S3-M1",
                    "check": "JSON valid",
                    "method": "json.loads()",
                    "threshold": "100% success",
                },
                {
                    "id": "S3-M2",
                    "check": "Province consistency",
                    "method": "authority check",
                    "threshold": "100% match",
                },
                {
                    "id": "S3-M3",
                    "check": "Critical fields filled",
                    "method": "gap classification",
                    "threshold": "≥80% complete",
                },
                {
                    "id": "S3-M4",
                    "check": "No hallucination",
                    "method": "cross-province dedup",
                    "threshold": "No duplicates",
                },
                {
                    "id": "S3-M5",
                    "check": "Search fallback complete",
                    "method": "completion_report.md",
                    "threshold": "All gaps addressed",
                },
            ]
        },
        "knowledge_refs": [
            {"id": "ERR-009", "title": "Authority mismatch"},
            {"id": "ERR-010", "title": "Hallucination detection"},
            {"id": "LRN-008", "title": "Truncation threshold"},
        ],
    }
