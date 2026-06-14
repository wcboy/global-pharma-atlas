#!/usr/bin/env python3
"""
Criteria Sync Utility
=====================

Synchronizes criteria across multiple sources:
- pipeline.json (stage definitions)
- criteria.json (E5 evaluation dimensions)
- specter-criteria.md (NanoSpecter checkpoints)

Ensures consistency and auto-generates specter-criteria.md from authoritative sources.

Usage:
    python3 criteria_sync.py --expert IEVBP --project-dir /path/to/BOT100
    python3 criteria_sync.py --expert IEVBP --check  # Only check consistency
    python3 criteria_sync.py --expert IEVBP --generate  # Force regenerate
"""

import os
import sys
import json
import argparse
import logging
import hashlib
from pathlib import Path
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent.parent / "src"))

logger = logging.getLogger("criteria_sync")
logger.setLevel(logging.INFO)
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))
logger.addHandler(handler)


# ─────────────────────────────────────────────────────────────────────────────
# Milestone Numbering Constants
# ─────────────────────────────────────────────────────────────────────────────
#
# These constants define the milestone numbering scheme for specter-criteria.md.
# Milestones are numbered sequentially within each stage:
#
#   M1: Stage started (always first)
#   M2..Mn: Deliverables (one milestone per deliverable)
#   M(n+1): Stage complete (always last)
#
# Example: Stage with 3 deliverables:
#   M1 = Stage started
#   M2, M3, M4 = Deliverables
#   M5 = Stage complete
#

class MilestoneIndex:
    """
    Milestone index calculator with named constants.

    Usage:
        idx = MilestoneIndex(num_deliverables=3)
        started_id = idx.started      # M1
        deliverable_ids = idx.deliverables  # [M2, M3, M4]
        complete_id = idx.complete    # M5
    """

    # Named offsets for milestone types
    OFFSET_STARTED = 1      # Stage started is always M1
    OFFSET_DELIVERABLE = 2  # First deliverable is M2

    def __init__(self, num_deliverables: int):
        """
        Initialize milestone index calculator.

        Args:
            num_deliverables: Number of deliverables in the stage
        """
        self.num_deliverables = num_deliverables

    @property
    def started(self) -> int:
        """Get milestone index for stage started (always M1)."""
        return self.OFFSET_STARTED

    @property
    def deliverables(self) -> List[int]:
        """Get milestone indices for deliverables (M2..Mn)."""
        return list(range(self.OFFSET_DELIVERABLE, self.OFFSET_DELIVERABLE + self.num_deliverables))

    @property
    def complete(self) -> int:
        """Get milestone index for stage complete (last milestone)."""
        return self.OFFSET_DELIVERABLE + self.num_deliverables

    def deliverable_index(self, deliverable_position: int) -> int:
        """
        Get milestone index for a specific deliverable.

        Args:
            deliverable_position: 0-indexed position in deliverables list

        Returns:
            Milestone index (M2-based)
        """
        return self.OFFSET_DELIVERABLE + deliverable_position


# Convenience functions
def get_started_milestone() -> int:
    """Get the milestone index for stage started (always M1)."""
    return MilestoneIndex.OFFSET_STARTED


def get_complete_milestone(num_deliverables: int) -> int:
    """Get the milestone index for stage complete."""
    return MilestoneIndex(num_deliverables).complete


class CriteriaSynchronizer:
    """
    Synchronizes criteria across pipeline.json, criteria.json, and specter-criteria.md.

    Authority hierarchy:
    1. pipeline.json (stage definitions, deliverables, supervisor_hooks)
    2. criteria.json (E5 evaluation dimensions, thresholds)
    3. specter-criteria.md (generated from above, can have manual additions)
    """

    @staticmethod
    def _compute_stable_hash(content: str) -> str:
        """
        Compute a stable hash using SHA256.

        Python's built-in hash() is not stable across sessions due to PYTHONHASHSEED
        randomization. SHA256 provides deterministic hashing.

        Args:
            content: String content to hash

        Returns:
            Hexadecimal hash string
        """
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def __init__(self, expert_id: str, project_dir: str):
        """
        Initialize synchronizer.

        Args:
            expert_id: Expert identifier (e.g., "IEVBP")
            project_dir: Path to BOT100 root
        """
        self.expert_id = expert_id
        self.project_dir = Path(project_dir)
        self.expert_dir = (
            self.project_dir
            / ".agents" / "skills" / "prospec" / "experts" / expert_id
        )

        # File paths
        self.pipeline_path = self.expert_dir / "pipeline.json"
        self.criteria_json_path = self.expert_dir / "criteria.json"
        self.specter_criteria_path = self.expert_dir / "specter-criteria.md"

        # Loaded data
        self.pipeline_data: Dict[str, Any] = {}
        self.criteria_json_data: Dict[str, Any] = {}
        self.specter_criteria_content: str = ""

    def load_all(self) -> bool:
        """Load all criteria files."""
        success = True

        if self.pipeline_path.exists():
            self.pipeline_data = json.loads(self.pipeline_path.read_text(encoding="utf-8"))
            logger.info(f"Loaded pipeline.json: {len(self.pipeline_data.get('stages', []))} stages")
        else:
            logger.warning(f"pipeline.json not found: {self.pipeline_path}")
            success = False

        if self.criteria_json_path.exists():
            self.criteria_json_data = json.loads(self.criteria_json_path.read_text(encoding="utf-8"))
            logger.info(f"Loaded criteria.json: version {self.criteria_json_data.get('version', '?')}")
        else:
            logger.warning(f"criteria.json not found: {self.criteria_json_path}")
            success = False

        if self.specter_criteria_path.exists():
            self.specter_criteria_content = self.specter_criteria_path.read_text(encoding="utf-8")
            logger.info(f"Loaded specter-criteria.md: {len(self.specter_criteria_content)} bytes")
        else:
            logger.info(f"specter-criteria.md not found (will be generated)")

        return success

    def check_consistency(self) -> List[Dict[str, Any]]:
        """
        Check consistency between criteria sources.

        Returns:
            List of inconsistency findings
        """
        findings = []

        # Check 1: Stages in pipeline.json should have corresponding E5 dimensions
        pipeline_stages = {s.get("id") for s in self.pipeline_data.get("stages", [])}
        criteria_stages = set(self.criteria_json_data.get("stages", {}).keys())

        missing_in_criteria = pipeline_stages - criteria_stages
        if missing_in_criteria:
            findings.append({
                "type": "MISSING_STAGE_IN_CRITERIA",
                "severity": "WARN",
                "detail": f"Stages in pipeline.json but not in criteria.json: {missing_in_criteria}",
            })

        missing_in_pipeline = criteria_stages - pipeline_stages
        if missing_in_pipeline:
            findings.append({
                "type": "ORPHAN_STAGE_IN_CRITERIA",
                "severity": "WARN",
                "detail": f"Stages in criteria.json but not in pipeline.json: {missing_in_pipeline}",
            })

        # Check 2: E5 supervisor dimensions should reference valid stages
        e5_dims = self.criteria_json_data.get("E5_supervisor_dimensions", {})
        for check in e5_dims.get("checks", []):
            check_id = check.get("id", "")
            script = check.get("script", "")
            if script:
                script_path = self.expert_dir / script
                if not script_path.exists():
                    findings.append({
                        "type": "MISSING_E5_SCRIPT",
                        "severity": "WARN",
                        "detail": f"E5 check {check_id} references missing script: {script}",
                    })

        # Check 3: specter-criteria.md milestones should match pipeline.json deliverables
        if self.specter_criteria_content:
            for stage in self.pipeline_data.get("stages", []):
                stage_id = stage.get("id", "")
                deliverables = stage.get("deliverables", [])

                # Check if milestone table exists for this stage
                if f"## {stage_id}" not in self.specter_criteria_content:
                    findings.append({
                        "type": "MISSING_STAGE_IN_SPECTER",
                        "severity": "INFO",
                        "detail": f"Stage {stage_id} not in specter-criteria.md",
                    })

        # Check 4: Version alignment
        pipeline_version = self.pipeline_data.get("version", "")
        criteria_version = self.criteria_json_data.get("version", "")
        if pipeline_version != criteria_version:
            findings.append({
                "type": "VERSION_MISMATCH",
                "severity": "INFO",
                "detail": f"pipeline.json v{pipeline_version} vs criteria.json v{criteria_version}",
            })

        return findings

    def generate_specter_criteria(self) -> str:
        """
        Generate specter-criteria.md from pipeline.json and criteria.json.

        Returns:
            Generated markdown content
        """
        lines = [
            f"# Specter Criteria — {self.expert_id} Expert",
            "",
            f"> Auto-generated from pipeline.json v{self.pipeline_data.get('version', '?')} and criteria.json v{self.criteria_json_data.get('version', '?')}",
            f"> Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            f"> Can be manually extended with expert-specific rules",
            "",
        ]

        # Generate milestone tables for each stage
        for stage in self.pipeline_data.get("stages", []):
            stage_id = stage.get("id", "")
            stage_name = stage.get("name", stage_id)
            deliverables = stage.get("deliverables", [])
            supervisor_hooks = stage.get("supervisor_hooks", {})

            # Create milestone index calculator
            milestone_idx = MilestoneIndex(num_deliverables=len(deliverables))

            lines.extend([
                f"## {stage_id} Milestones",
                "",
                "| ID | Check | Method | Threshold |",
                "|----|-------|--------|-----------|",
            ])

            # M1: Stage started
            lines.append(f"| {stage_id}-M{milestone_idx.started} | {stage_name} started | harness.json status | in_progress |")

            # M2+: Deliverables
            for i, deliverable in enumerate(deliverables):
                file_pattern = deliverable.get("file", "")
                description = deliverable.get("description", "")[:40]

                # Determine method
                if file_pattern.endswith(".json"):
                    method = "json.loads()"
                elif file_pattern.endswith(".md"):
                    method = "validate_md_content()"
                elif file_pattern.endswith(".csv"):
                    method = "test -f"
                else:
                    method = "test -f"

                threshold = "exists"
                if "{province}" in file_pattern or "{prov}" in file_pattern:
                    threshold = "≥80% provinces"

                m_idx = milestone_idx.deliverable_index(i)
                lines.append(f"| {stage_id}-M{m_idx} | Deliverable: {description} | {method} | {threshold} |")

            # M-last: Stage complete
            lines.append(f"| {stage_id}-M{milestone_idx.complete} | {stage_name} complete | harness.json status | completed |")
            lines.append("")

        # Add interrupt rules
        lines.extend([
            "## Interrupt Rules",
            "",
            "| Suspicion Level | Action |",
            "|-----------------|--------|",
            "| 0-5 | Continue, log warnings |",
            "| 6-9 | Pause batch, request E5 review |",
            "| 10-14 | Soft interrupt, block stage |",
            "| 15 | Hard interrupt, escalate to human |",
            "",
        ])

        # Add E5 mid-check criteria summary
        e5_dims = self.criteria_json_data.get("E5_supervisor_dimensions", {})
        if e5_dims:
            lines.extend([
                "## E5 Mid-Check Criteria",
                "",
                "| ID | Name | Description |",
                "|----|------|-------------|",
            ])

            for check in e5_dims.get("checks", []):
                check_id = check.get("id", "")
                name = check.get("name", "")
                desc = check.get("description", "")[:60]
                lines.append(f"| {check_id} | {name} | {desc} |")

            lines.append("")

            # Mid-check criteria
            mid_checks = e5_dims.get("mid_check_criteria", [])
            if mid_checks:
                lines.extend([
                    "## E5 Mid-Check (Batch) Criteria",
                    "",
                    "| ID | Name | Trigger |",
                    "|----|------|---------|",
                ])
                for check in mid_checks:
                    check_id = check.get("id", "")
                    name = check.get("name", "")
                    threshold = check.get("escalation_threshold", check.get("pass_threshold", ""))
                    lines.append(f"| {check_id} | {name} | {threshold} |")

                lines.append("")

        # Add knowledge references
        knowledge_refs = self._extract_knowledge_refs()
        if knowledge_refs:
            lines.extend([
                "## Knowledge References",
                "",
            ])
            for ref in knowledge_refs[:15]:
                lines.append(f"- [{ref['id']}] {ref['title']}")
            lines.append("")

        # Add check functions reference
        lines.extend([
            "## Check Functions Reference",
            "",
            "### validate_md_content()",
            "Checks:",
            "1. File exists",
            "2. Size ≥ 200B",
            "3. First line has no poison words (404, not found, error, 找不到, 已撤稿)",
            "4. UTF-8 encoding valid",
            "",
            "### authority_check()",
            "Checks that `province` field matches `issuing_authority` field in JSON.",
            "",
            "### gap_classification()",
            "Classifies missing fields:",
            "- **COMPLETE**: All critical fields populated",
            "- **MINOR_GAP**: Non-critical fields missing",
            "- **CRITICAL_GAP**: Critical fields (doc_number, effective_date, issuing_authority) missing",
            "- **EMPTY_EXTRACTION**: Extraction fundamentally failed",
            "",
            "### cross_province_dedup()",
            "Detects potential hallucination by checking for identical text blocks across provinces.",
            "",
        ])

        return "\n".join(lines)

    def _extract_knowledge_refs(self) -> List[Dict[str, str]]:
        """Extract knowledge references from criteria.json."""
        refs = []

        # From E5 dimensions
        e5_dims = self.criteria_json_data.get("E5_supervisor_dimensions", {})
        for check in e5_dims.get("checks", []):
            ref = check.get("reference", "")
            if ref:
                # Parse reference like "F016, F017, LRN-010"
                import re
                ids = re.findall(r'(ERR-\d+|LRN-\d+|F\d+)', ref)
                for id_ in ids:
                    refs.append({"id": id_, "title": check.get("name", "")})

        # Deduplicate
        seen = set()
        unique_refs = []
        for ref in refs:
            if ref["id"] not in seen:
                seen.add(ref["id"])
                unique_refs.append(ref)

        return unique_refs

    def sync(self, force: bool = False) -> bool:
        """
        Synchronize criteria files.

        Args:
            force: Force regeneration even if not needed

        Returns:
            True if any changes were made
        """
        self.load_all()

        # Check consistency
        findings = self.check_consistency()

        critical_findings = [f for f in findings if f["severity"] in ("ERROR", "CRITICAL")]
        if critical_findings:
            logger.error(f"Critical inconsistencies found: {len(critical_findings)}")
            for f in critical_findings:
                logger.error(f"  - {f['type']}: {f['detail']}")
            return False

        # Generate specter-criteria.md
        generated = self.generate_specter_criteria()

        # Check if regeneration needed
        needs_update = force
        if not needs_update and self.specter_criteria_path.exists():
            # Use stable SHA256 hash instead of Python's built-in hash()
            # which is randomized across sessions due to PYTHONHASHSEED
            current_hash = self._compute_stable_hash(self.specter_criteria_content)
            new_hash = self._compute_stable_hash(generated)
            if current_hash != new_hash:
                needs_update = True
                logger.info("specter-criteria.md is out of sync")

        if needs_update or not self.specter_criteria_path.exists():
            # Backup existing
            if self.specter_criteria_path.exists():
                backup_path = self.specter_criteria_path.with_suffix(".md.bak")
                self.specter_criteria_path.rename(backup_path)
                logger.info(f"Backed up to {backup_path}")

            # Write new
            self.specter_criteria_path.write_text(generated, encoding="utf-8")
            logger.info(f"Generated {self.specter_criteria_path}")
            return True

        logger.info("All criteria files are in sync")
        return False


def main():
    parser = argparse.ArgumentParser(description="Criteria Sync Utility")
    parser.add_argument("--expert", required=True, help="Expert ID (e.g., IEVBP)")
    parser.add_argument("--project-dir", required=True, help="BOT100 root directory")
    parser.add_argument("--check", action="store_true", help="Only check consistency, don't sync")
    parser.add_argument("--generate", action="store_true", help="Force regeneration")
    args = parser.parse_args()

    syncer = CriteriaSynchronizer(expert_id=args.expert, project_dir=args.project_dir)

    if args.check:
        syncer.load_all()
        findings = syncer.check_consistency()

        print(f"\nConsistency Check Results ({len(findings)} findings):")
        print("=" * 60)

        for f in findings:
            sev = f["severity"]
            icon = {"ERROR": "🔴", "WARN": "🟡", "INFO": "ℹ️"}.get(sev, "❓")
            print(f"{icon} [{f['type']}] {f['detail']}")

        sys.exit(1 if any(f["severity"] in ("ERROR", "CRITICAL") for f in findings) else 0)

    else:
        changed = syncer.sync(force=args.generate)
        if changed:
            print("✅ Criteria synchronized successfully")
        else:
            print("✅ Criteria already in sync")


if __name__ == "__main__":
    main()
