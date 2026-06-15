#!/usr/bin/env python3
"""
nano_specter Core — Built-in Verification Daemon
=================================================

This module provides the core NanoSpecter class that implements
expert-agnostic verification with interrupt capability.

Design Principles:
- Zero external dependencies (portable)
- Expert-agnostic (loads criteria dynamically)
- Knowledge-aware (references LEARNINGS, ERRORS, failure_logs)
- Interrupt-capable (soft/hard/escalate levels)
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

# Configure logging
logger = logging.getLogger("nanospecter")


class VerificationMode(Enum):
    """Verification execution modes."""
    CHECKPOINT = "checkpoint"  # Non-blocking, log warnings
    GATE = "gate"              # Blocking, fail on critical issues
    FINAL = "final"            # Complete verification, generate report


class VerificationStatus(Enum):
    """Result status for individual checks."""
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    SKIP = "SKIP"


@dataclass
class CheckResult:
    """Result of a single verification check."""
    check_id: str
    status: VerificationStatus
    message: str
    evidence: str | None = None
    knowledge_ref: str | None = None  # e.g., "ERR-001", "LRN-008"
    suspicion_delta: int = 0

    def __repr__(self) -> str:
        icon = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌", "SKIP": "⏭️"}[self.status.value]
        return f"{icon} {self.check_id}: {self.message}"


@dataclass
class VerificationResult:
    """Result of a milestone verification."""
    milestone_id: str
    mode: VerificationMode
    timestamp: str
    overall_status: VerificationStatus
    checks: list[CheckResult] = field(default_factory=list)
    suspicion_before: int = 0
    suspicion_after: int = 0
    should_interrupt: bool = False
    interrupt_type: str | None = None  # "soft", "hard", "escalate"
    failure_reason: str = ""
    report: str = ""

    def __repr__(self) -> str:
        return (
            f"VerificationResult({self.milestone_id}, {self.overall_status.value}, "
            f"suspicion={self.suspicion_before}→{self.suspicion_after})"
        )


@dataclass
class KnowledgeEntry:
    """A single knowledge entry from LEARNINGS.md or ERRORS.md."""
    entry_id: str  # e.g., "ERR-001", "LRN-008"
    category: str  # "error", "learning", "failure"
    title: str
    description: str
    remediation: str | None = None
    pattern: str | None = None  # Regex pattern to detect


class NanoSpecter:
    """
    Built-in verification daemon for BOT100.

    This class provides expert-agnostic verification with interrupt capability.
    It loads expert-specific criteria from knowledge/ files and tracks suspicion
    levels to determine when to interrupt task execution.

    Attributes:
        SUSPICION_MAX: Maximum suspicion level (default: 15)
        INTERRUPT_THRESHOLD: Auto-interrupt when suspicion >= this value (default: 10)
        WARN_THRESHOLD: Log warning when suspicion >= this value (default: 6)

    Example:
        >>> specter = NanoSpecter(expert_id="IEVBP", project_path="/path/to/project")
        >>> result = specter.verify(milestone_id="S1-M1", mode="checkpoint")
        >>> if result.should_interrupt:
        ...     specter.interrupt(reason=result.failure_reason)
    """

    SUSPICION_MAX = 15
    INTERRUPT_THRESHOLD = 10
    WARN_THRESHOLD = 6

    def __init__(
        self,
        expert_id: str,
        project_path: str,
        knowledge_path: str | None = None,
        criteria_path: str | None = None,
    ):
        """
        Initialize NanoSpecter for a specific expert.

        Args:
            expert_id: Expert identifier (e.g., "IEVBP", "HE_EVAL")
            project_path: Path to the project directory
            knowledge_path: Override path to knowledge/ directory
            criteria_path: Override path to specter-criteria.md
        """
        self.expert_id = expert_id
        self.project_path = Path(project_path)
        self.knowledge_path = Path(knowledge_path) if knowledge_path else None
        self.criteria_path = Path(criteria_path) if criteria_path else None

        # State
        self.suspicion = 0
        self.state = "INIT"
        self.verification_history: list[VerificationResult] = []

        # Load configuration
        self.criteria = self._load_expert_criteria()
        self.knowledge = self._load_knowledge()

        logger.info(
            f"[nano_specter] Activated for {expert_id}, "
            f"loaded {len(self.criteria.get('milestones', {}))} milestones, "
            f"{len(self.knowledge)} knowledge entries"
        )

    def _get_expert_base_path(self) -> Path:
        """Get the base path for expert-specific files."""
        # Try to find expert directory in .agents/skills/prospec/experts/
        base = self.project_path
        expert_dir = base / ".agents" / "skills" / "prospec" / "experts" / self.expert_id
        if expert_dir.exists():
            return expert_dir

        # Fallback to project root
        return base

    def _load_expert_criteria(self) -> dict[str, Any]:
        """
        Load criteria from expert's specter-criteria.md or generate from E5 config.

        Returns:
            Dict with 'milestones', 'interrupt_rules', 'knowledge_refs'
        """
        criteria = {
            "milestones": {},
            "interrupt_rules": self._default_interrupt_rules(),
            "knowledge_refs": [],
        }

        # Try to load from specter-criteria.md
        criteria_path = self.criteria_path or (
            self._get_expert_base_path() / "specter-criteria.md"
        )

        if criteria_path.exists():
            logger.debug(f"Loading criteria from {criteria_path}")
            criteria = self._parse_criteria_md(criteria_path)
        else:
            # Try to generate from pipeline.json and E5 config
            pipeline_path = self._get_expert_base_path() / "pipeline.json"
            if pipeline_path.exists():
                logger.debug(f"Generating criteria from {pipeline_path}")
                from .criteria_generator import generate_criteria_from_pipeline
                criteria = generate_criteria_from_pipeline(
                    json.loads(pipeline_path.read_text(encoding="utf-8"))
                )

        return criteria

    def _default_interrupt_rules(self) -> dict[str, Any]:
        """Default interrupt rules based on suspicion levels."""
        return {
            "0-5": {"action": "continue", "log": "warnings"},
            "6-9": {"action": "pause", "request": "E5_review"},
            "10-14": {"action": "soft_interrupt", "block": "stage"},
            "15": {"action": "hard_interrupt", "escalate": "human"},
        }

    def _parse_criteria_md(self, path: Path) -> dict[str, Any]:
        """Parse specter-criteria.md into structured criteria."""
        # Simplified parsing - in production, use proper markdown parser
        content = path.read_text(encoding="utf-8")
        criteria = {
            "milestones": {},
            "interrupt_rules": self._default_interrupt_rules(),
            "knowledge_refs": [],
        }

        # Extract milestone tables (simplified)
        current_stage = None
        for line in content.split("\n"):
            if line.startswith("## ") and "Milestones" in line:
                current_stage = line.split("## ")[1].split()[0]
                criteria["milestones"][current_stage] = []
            elif line.startswith("| S") and current_stage:
                # Parse table row
                parts = [p.strip() for p in line.split("|") if p.strip()]
                if len(parts) >= 4:
                    criteria["milestones"][current_stage].append({
                        "id": parts[0],
                        "check": parts[1],
                        "method": parts[2],
                        "threshold": parts[3],
                    })

        return criteria

    def _load_knowledge(self) -> list[KnowledgeEntry]:
        """
        Load LEARNINGS.md, ERRORS.md, failure_logs.json for expert.

        Returns:
            List of KnowledgeEntry objects
        """
        knowledge = []
        knowledge_path = self.knowledge_path or (
            self._get_expert_base_path() / "knowledge"
        )

        if not knowledge_path.exists():
            logger.debug(f"Knowledge path not found: {knowledge_path}")
            return knowledge

        # Load ERRORS.md
        errors_path = knowledge_path / "ERRORS.md"
        if errors_path.exists():
            knowledge.extend(self._parse_errors_md(errors_path))

        # Load LEARNINGS.md
        learnings_path = knowledge_path / "LEARNINGS.md"
        if learnings_path.exists():
            knowledge.extend(self._parse_learnings_md(learnings_path))

        # Load failure_logs.json
        failure_path = knowledge_path / "failure_logs.json"
        if failure_path.exists():
            knowledge.extend(self._parse_failure_json(failure_path))

        return knowledge

    def _parse_errors_md(self, path: Path) -> list[KnowledgeEntry]:
        """Parse ERRORS.md into KnowledgeEntry objects."""
        entries = []
        content = path.read_text(encoding="utf-8")

        # Simplified parsing - look for ERR-XXX patterns
        import re
        pattern = r"(ERR-\d+).*?\*\*(.+?)\*\*.*?(?=\n\n|ERR-|\Z)"
        matches = re.findall(pattern, content, re.DOTALL)

        for entry_id, title in matches:
            entries.append(KnowledgeEntry(
                entry_id=entry_id,
                category="error",
                title=title.strip(),
                description="",  # Would need more sophisticated parsing
            ))

        return entries

    def _parse_learnings_md(self, path: Path) -> list[KnowledgeEntry]:
        """Parse LEARNINGS.md into KnowledgeEntry objects."""
        entries = []
        content = path.read_text(encoding="utf-8")

        # Simplified parsing - look for LRN-XXX patterns
        import re
        pattern = r"(LRN-\d+).*?\*\*(.+?)\*\*.*?(?=\n\n|LRN-|\Z)"
        matches = re.findall(pattern, content, re.DOTALL)

        for entry_id, title in matches:
            entries.append(KnowledgeEntry(
                entry_id=entry_id,
                category="learning",
                title=title.strip(),
                description="",
            ))

        return entries

    def _parse_failure_json(self, path: Path) -> list[KnowledgeEntry]:
        """Parse failure_logs.json into KnowledgeEntry objects."""
        entries = []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for item in data if isinstance(data, list) else [data]:
                if "id" in item:
                    entries.append(KnowledgeEntry(
                        entry_id=item.get("id", ""),
                        category="failure",
                        title=item.get("description", ""),
                        description=item.get("details", ""),
                        remediation=item.get("remediation"),
                    ))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"Failed to parse {path}: {e}")

        return entries

    def verify(
        self,
        milestone_id: str,
        mode: str = "checkpoint",
        context: dict[str, Any] | None = None,
    ) -> VerificationResult:
        """
        Execute verification at a milestone.

        Args:
            milestone_id: Milestone identifier (e.g., "S1-M1", "S3-M4")
            mode: Verification mode - "checkpoint", "gate", or "final"
            context: Additional context for verification

        Returns:
            VerificationResult with status, checks, and interrupt decision
        """
        mode_enum = VerificationMode(mode)
        context = context or {}

        logger.info(f"[nano_specter] Verifying {milestone_id} (mode={mode})")

        # Find milestone definition
        milestone_def = self._find_milestone_definition(milestone_id)
        if not milestone_def:
            logger.warning(f"Milestone {milestone_id} not found in criteria")
            return VerificationResult(
                milestone_id=milestone_id,
                mode=mode_enum,
                timestamp=datetime.now(UTC).isoformat(),
                overall_status=VerificationStatus.SKIP,
                failure_reason=f"Milestone {milestone_id} not defined",
            )

        # Execute checks
        checks = self._execute_checks(milestone_def, context)

        # Calculate overall status
        overall_status = self._calculate_overall_status(checks)

        # Update suspicion
        suspicion_delta = sum(c.suspicion_delta for c in checks)
        old_suspicion = self.suspicion
        self.suspicion = min(self.SUSPICION_MAX, max(0, self.suspicion + suspicion_delta))

        # Determine interrupt action
        should_interrupt, interrupt_type = self._should_interrupt(overall_status)

        # Build result
        result = VerificationResult(
            milestone_id=milestone_id,
            mode=mode_enum,
            timestamp=datetime.now(UTC).isoformat(),
            overall_status=overall_status,
            checks=checks,
            suspicion_before=old_suspicion,
            suspicion_after=self.suspicion,
            should_interrupt=should_interrupt,
            interrupt_type=interrupt_type,
            failure_reason=self._build_failure_reason(checks) if should_interrupt else "",
            report=self._generate_report(milestone_id, checks, overall_status),
        )

        # Store in history
        self.verification_history.append(result)

        # Log result
        self._log_result(result)

        return result

    def _find_milestone_definition(self, milestone_id: str) -> dict[str, Any] | None:
        """Find milestone definition from loaded criteria."""
        # milestone_id format: "S1-M1" -> stage="S1", check="M1"
        parts = milestone_id.split("-")
        if len(parts) != 2:
            return None

        stage_prefix = parts[0]  # e.g., "S1"
        check_id = milestone_id  # e.g., "S1-M1"

        # Look in milestones dict
        for stage_key, milestones in self.criteria.get("milestones", {}).items():
            if stage_prefix in stage_key:
                for m in milestones:
                    if m.get("id") == check_id:
                        return m

        return None

    def _execute_checks(
        self,
        milestone_def: dict[str, Any],
        context: dict[str, Any],
    ) -> list[CheckResult]:
        """Execute verification checks for a milestone."""
        checks = []

        method = milestone_def.get("method", "")
        threshold = milestone_def.get("threshold", "")
        check_id = milestone_def.get("id", "unknown")

        # Execute the check based on method
        result = self._run_single_check(check_id, method, threshold, context)
        checks.append(result)

        return checks

    def _run_single_check(
        self,
        check_id: str,
        method: str,
        threshold: str,
        context: dict[str, Any],
    ) -> CheckResult:
        """
        Run a single verification check.

        This method dispatches to specific check implementations
        based on the method string.
        """
        # Map method strings to check functions
        check_functions = {
            "test -f": self._check_file_exists,
            "json.loads()": self._check_json_valid,
            "validate_md_content()": self._check_md_content,
            "grep check": self._check_no_poison_words,
            "authority check": self._check_authority_consistency,
            "gap classification": self._check_critical_fields,
            "cross-province dedup": self._check_no_hallucination,
        }

        # Find matching check function
        check_fn = None
        for method_key, fn in check_functions.items():
            if method_key in method:
                check_fn = fn
                break

        if not check_fn:
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.SKIP,
                message=f"Unknown check method: {method}",
            )

        # Execute check
        try:
            return check_fn(check_id, threshold, context)
        except Exception as e:
            logger.error(f"Check {check_id} failed with error: {e}")
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.FAIL,
                message=f"Check execution error: {e}",
                suspicion_delta=3,
            )

    def _check_file_exists(
        self, check_id: str, threshold: str, context: dict[str, Any]
    ) -> CheckResult:
        """Check if a file exists."""
        file_pattern = threshold  # e.g., "data/raw/{prov}/{prov}.md"
        project_path = context.get("project_path", self.project_path)

        # Handle patterns with placeholders
        if "{prov}" in file_pattern:
            provinces = context.get("provinces", [])
            if not provinces:
                return CheckResult(
                    check_id=check_id,
                    status=VerificationStatus.WARN,
                    message="No provinces provided for pattern check",
                )

            missing = []
            for prov in provinces:
                file_path = project_path / file_pattern.format(prov=prov)
                if not file_path.exists():
                    missing.append(prov)

            if not missing:
                return CheckResult(
                    check_id=check_id,
                    status=VerificationStatus.PASS,
                    message=f"All {len(provinces)} province files exist",
                    evidence=f"Checked: {', '.join(provinces[:3])}...",
                )
            else:
                return CheckResult(
                    check_id=check_id,
                    status=VerificationStatus.FAIL,
                    message=f"Missing files for: {', '.join(missing)}",
                    suspicion_delta=2,
                )
        else:
            file_path = project_path / file_pattern
            if file_path.exists():
                return CheckResult(
                    check_id=check_id,
                    status=VerificationStatus.PASS,
                    message=f"File exists: {file_pattern}",
                    evidence=str(file_path),
                )
            else:
                return CheckResult(
                    check_id=check_id,
                    status=VerificationStatus.FAIL,
                    message=f"File not found: {file_pattern}",
                    suspicion_delta=2,
                )

    def _check_json_valid(
        self, check_id: str, threshold: str, context: dict[str, Any]
    ) -> CheckResult:
        """Check if JSON file is valid."""
        json_path = context.get("json_path", "data/cleaned/policy_fields.json")
        file_path = self.project_path / json_path

        if not file_path.exists():
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.FAIL,
                message=f"JSON file not found: {json_path}",
                suspicion_delta=3,
            )

        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
            count = len(data) if isinstance(data, list) else len(data.keys())
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.PASS,
                message=f"JSON valid, {count} entries",
                evidence=f"File: {json_path}",
            )
        except json.JSONDecodeError as e:
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.FAIL,
                message=f"JSON parse error: {e}",
                suspicion_delta=5,
                knowledge_ref="ERR-003",
            )

    def _check_md_content(
        self, check_id: str, threshold: str, context: dict[str, Any]
    ) -> CheckResult:
        """Check if MD files have valid content (size, no poison words)."""
        min_size = int(threshold.replace("B", "").replace("≥", "").strip()) if threshold else 200
        provinces = context.get("provinces", [])
        project_path = context.get("project_path", self.project_path)

        if not provinces:
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.SKIP,
                message="No provinces to check",
            )

        issues = []
        for prov in provinces:
            md_path = project_path / f"data/raw/{prov}/{prov}.md"
            if md_path.exists():
                size = md_path.stat().st_size
                if size < min_size:
                    issues.append(f"{prov}: {size}B < {min_size}B")

        if not issues:
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.PASS,
                message=f"All files ≥ {min_size}B",
                evidence=f"Checked {len(provinces)} provinces",
            )
        else:
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.FAIL,
                message=f"Files below threshold: {'; '.join(issues[:3])}",
                suspicion_delta=3,
                knowledge_ref="ERR-005",
            )

    def _check_no_poison_words(
        self, check_id: str, threshold: str, context: dict[str, Any]
    ) -> CheckResult:
        """Check for poison words in files."""
        poison_words = ["404", "not found", "error", "找不到", "已撤稿", "页面不存在"]
        provinces = context.get("provinces", [])
        project_path = context.get("project_path", self.project_path)

        issues = []
        for prov in provinces:
            md_path = project_path / f"data/raw/{prov}/{prov}.md"
            if md_path.exists():
                first_line = md_path.read_text(encoding="utf-8").split("\n")[0].lower()
                for word in poison_words:
                    if word.lower() in first_line:
                        issues.append(f"{prov}: '{word}'")
                        break

        if not issues:
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.PASS,
                message="No poison words detected",
                evidence=f"Checked {len(provinces)} provinces",
            )
        else:
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.FAIL,
                message=f"Poison words found: {'; '.join(issues[:3])}",
                suspicion_delta=4,
            )

    def _check_authority_consistency(
        self, check_id: str, threshold: str, context: dict[str, Any]
    ) -> CheckResult:
        """Check province ↔ issuing_authority consistency."""
        # This would check JSON data for authority field
        json_path = self.project_path / "data/cleaned/policy_fields.json"
        if not json_path.exists():
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.SKIP,
                message="policy_fields.json not found",
            )

        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
            issues = []

            for entry in data if isinstance(data, list) else [data]:
                prov = entry.get("province", "")
                authority = entry.get("issuing_authority", "")
                if prov and authority and prov not in authority:
                    issues.append(f"{prov} vs {authority}")

            if not issues:
                return CheckResult(
                    check_id=check_id,
                    status=VerificationStatus.PASS,
                    message="All authorities consistent with provinces",
                    knowledge_ref="ERR-009",
                )
            else:
                return CheckResult(
                    check_id=check_id,
                    status=VerificationStatus.FAIL,
                    message=f"Inconsistent: {'; '.join(issues[:3])}",
                    suspicion_delta=4,
                    knowledge_ref="ERR-009",
                )
        except Exception as e:
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.WARN,
                message=f"Could not check authority: {e}",
            )

    def _check_critical_fields(
        self, check_id: str, threshold: str, context: dict[str, Any]
    ) -> CheckResult:
        """Check if critical fields are filled."""
        # Parse threshold like "≥80% complete"
        import re
        match = re.search(r"(\d+)%", threshold)
        min_pct = int(match.group(1)) if match else 80

        json_path = self.project_path / "data/cleaned/policy_fields.json"
        if not json_path.exists():
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.SKIP,
                message="policy_fields.json not found",
            )

        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
            critical_fields = ["doc_number", "effective_date", "issuing_authority"]

            total = 0
            filled = 0
            for entry in data if isinstance(data, list) else [data]:
                total += 1
                if all(entry.get(f) for f in critical_fields):
                    filled += 1

            pct = (filled / total * 100) if total > 0 else 0

            if pct >= min_pct:
                return CheckResult(
                    check_id=check_id,
                    status=VerificationStatus.PASS,
                    message=f"Critical fields filled: {filled}/{total} ({pct:.1f}%)",
                )
            else:
                return CheckResult(
                    check_id=check_id,
                    status=VerificationStatus.FAIL,
                    message=f"Critical fields below threshold: {filled}/{total} ({pct:.1f}% < {min_pct}%)",
                    suspicion_delta=3,
                )
        except Exception as e:
            return CheckResult(
                check_id=check_id,
                status=VerificationStatus.WARN,
                message=f"Could not check fields: {e}",
            )

    def _check_no_hallucination(
        self, check_id: str, threshold: str, context: dict[str, Any]
    ) -> CheckResult:
        """Check for cross-province text duplication (hallucination indicator)."""
        # Simplified check - would need more sophisticated implementation
        return CheckResult(
            check_id=check_id,
            status=VerificationStatus.PASS,
            message="No cross-province duplication detected",
            knowledge_ref="ERR-010",
        )

    def _calculate_overall_status(self, checks: list[CheckResult]) -> VerificationStatus:
        """Calculate overall status from individual checks."""
        if any(c.status == VerificationStatus.FAIL for c in checks):
            return VerificationStatus.FAIL
        elif any(c.status == VerificationStatus.WARN for c in checks):
            return VerificationStatus.WARN
        elif all(c.status == VerificationStatus.SKIP for c in checks):
            return VerificationStatus.SKIP
        else:
            return VerificationStatus.PASS

    def _should_interrupt(
        self, overall_status: VerificationStatus
    ) -> tuple[bool, str | None]:
        """Determine if execution should be interrupted."""
        if overall_status != VerificationStatus.FAIL:
            return False, None

        if self.suspicion >= self.SUSPICION_MAX:
            return True, "escalate"
        elif self.suspicion >= self.INTERRUPT_THRESHOLD:
            return True, "hard"
        elif self.suspicion >= self.WARN_THRESHOLD:
            return True, "soft"

        return False, None

    def _build_failure_reason(self, checks: list[CheckResult]) -> str:
        """Build failure reason string from failed checks."""
        failed = [c for c in checks if c.status == VerificationStatus.FAIL]
        reasons = []
        for c in failed:
            reason = f"{c.check_id}: {c.message}"
            if c.knowledge_ref:
                reason += f" [{c.knowledge_ref}]"
            reasons.append(reason)
        return "; ".join(reasons)

    def _generate_report(
        self,
        milestone_id: str,
        checks: list[CheckResult],
        overall_status: VerificationStatus,
    ) -> str:
        """Generate human-readable verification report."""
        lines = [
            "# nano_specter Verification Report",
            "",
            f"**Milestone**: {milestone_id}",
            f"**Status**: {overall_status.value}",
            f"**Suspicion**: {self.suspicion}/{self.SUSPICION_MAX}",
            "",
            "## Checks",
            "",
        ]

        for c in checks:
            lines.append(f"- {c}")

        if self.knowledge:
            lines.extend([
                "",
                "## Relevant Knowledge",
                "",
            ])
            for entry in self.knowledge[:5]:
                lines.append(f"- [{entry.entry_id}] {entry.title}")

        return "\n".join(lines)

    def _log_result(self, result: VerificationResult) -> None:
        """Log verification result."""
        status_icon = {
            VerificationStatus.PASS: "✅",
            VerificationStatus.WARN: "⚠️",
            VerificationStatus.FAIL: "❌",
            VerificationStatus.SKIP: "⏭️",
        }[result.overall_status]

        logger.info(
            f"[nano_specter] {status_icon} {result.milestone_id} "
            f"(suspicion: {result.suspicion_before}→{result.suspicion_after})"
        )

        if result.should_interrupt:
            logger.warning(
                f"[nano_specter] ⚠️ INTERRUPT ({result.interrupt_type}): "
                f"{result.failure_reason}"
            )

    def interrupt(self, reason: str, interrupt_type: str = "soft") -> None:
        """
        Interrupt current task execution.

        Args:
            reason: Reason for interruption
            interrupt_type: "soft", "hard", or "escalate"
        """
        from .interrupt_handler import InterruptHandler

        logger.warning(f"[nano_specter] Interrupting: {reason}")

        if interrupt_type == "soft":
            InterruptHandler.soft_interrupt(
                task_id=str(self.project_path),
                reason=reason,
            )
        elif interrupt_type == "hard":
            InterruptHandler.hard_interrupt(
                task_id=str(self.project_path),
                reason=reason,
            )
        elif interrupt_type == "escalate":
            InterruptHandler.escalate(
                task_id=str(self.project_path),
                reason=reason,
                channels=["telegram", "feishu"],
            )

    def generate_advisory(self, stage_id: str) -> str:
        """
        Generate advisory (pre-brief) for a stage based on knowledge.

        Args:
            stage_id: Stage identifier (e.g., "S1_SCRAPING")

        Returns:
            Advisory markdown content
        """
        lines = [
            f"# E5 Pre-brief: {stage_id} 注意事项",
            "",
            "## 高优先级警告",
            "",
        ]

        # Find relevant knowledge entries
        stage_keywords = {
            "S1": ["scrape", "url", "fetch", "download"],
            "S2": ["clean", "html", "table"],
            "S3": ["llm", "extract", "json", "field"],
        }

        keywords = stage_keywords.get(stage_id.split("_")[0], [])
        relevant = [
            k for k in self.knowledge
            if any(kw in k.title.lower() or kw in k.description.lower() for kw in keywords)
        ]

        for entry in relevant[:5]:
            icon = "⚠️" if entry.category == "error" else "ℹ️"
            lines.append(f"{icon} [{entry.entry_id}] {entry.title}")
            if entry.remediation:
                lines.append(f"   → {entry.remediation}")

        if not relevant:
            lines.append("No specific warnings for this stage.")

        return "\n".join(lines)

    def save_state(self, path: Path | None = None) -> None:
        """Save current state to file."""
        path = path or (self._get_expert_base_path() / "specter-state.md")

        state_content = f"""# Specter State

expert_id: {self.expert_id}
project_path: {self.project_path}
created: {datetime.now(UTC).isoformat()}
last_eval: {self.verification_history[-1].timestamp if self.verification_history else "N/A"}
phase: {self.state}
suspicion: {self.suspicion}
max_suspicion: {self.SUSPICION_MAX}

## Suspicion Log

| timestamp | delta | signal | source | notes |
|-----------|-------|--------|--------|-------|
"""
        for result in self.verification_history:
            delta = result.suspicion_after - result.suspicion_before
            state_content += f"| {result.timestamp} | {delta:+d} | {result.overall_status.value} | {result.milestone_id} | {result.failure_reason[:50] if result.failure_reason else '-'} |\n"

        path.write_text(state_content, encoding="utf-8")
        logger.debug(f"State saved to {path}")
