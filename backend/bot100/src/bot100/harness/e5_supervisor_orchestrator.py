"""
BOT100 Harness — E5 Supervisor Orchestrator

Orchestrates E5 Supervisor's intervention modes using Claude Code's
Agent tool for True Fission execution.

E5 has three intervention modes:
1. Pre-brief (Advisory): Generate warnings before a stage starts
2. Mid-check (Advisory → Blocking): Sample check during batch processing
3. Post-review (Blocking): Full review after stage completion

Usage:
    orchestrator = E5SupervisorOrchestrator(bot_root="/path/to/BOT100")
    orchestrator.prepare_prebrief(stage_id="S1_SCRAPING")
    orchestrator.prepare_midcheck(batch_id=1, batch_results=[...])
    orchestrator.prepare_postreview(stage_id="S3_LLM_EXTRACTION", deliverables=[...])
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

logger = logging.getLogger("BOT100_E5Supervisor")


class InterventionMode(StrEnum):
    """E5 intervention modes."""
    PRE_BRIEF = "pre_brief"
    MID_CHECK = "mid_check"
    POST_REVIEW = "post_review"


class Verdict(StrEnum):
    """E5 review verdicts."""
    PASS = "PASS"
    PASS_WITH_WARNINGS = "PASS_WITH_WARNINGS"
    BLOCKED = "BLOCKED"


@dataclass
class E5Context:
    """Context for E5 intervention."""
    mode: InterventionMode
    stage_id: str
    council_owner: str
    deliverables: list[dict[str, Any]] = field(default_factory=list)
    criteria: dict[str, Any] = field(default_factory=dict)
    knowledge_loaded: bool = False


@dataclass
class E5Result:
    """Result of E5 intervention."""
    mode: InterventionMode
    stage_id: str
    verdict: Verdict
    findings: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    new_learnings: list[str] = field(default_factory=list)
    checklist_ticks: list[str] = field(default_factory=list)


# Stage to council owner mapping
STAGE_OWNERS = {
    "S0_REQUIREMENT_DIALOGUE": "E1_strategist",
    "S0_SCOPE_CONFIRMATION": "E1_strategist",
    "S1_SCRAPING": "E2_collector",
    "S2_CLEANING": "E2_collector",
    "S3_LLM_EXTRACTION": "E2_collector",
    "S4_DATABASE_CONSTRUCTION": "E3_data_architect",
    "S5_ITS_MODELING": "E4_analyst",
    "S6_VISUALIZATION": "E4_analyst",
    "S7_REPORT": "E4_analyst",
}


class E5SupervisorOrchestrator:
    """
    Orchestrates E5 Supervisor's True Fission execution.

    E5 is the "quality brain" of the IEVBP Expert Council with two core capabilities:
    1. Knowledge Injection: Deep understanding of historical lessons
    2. Independent Audit: Objective evaluation with historical pattern matching

    True Fission ensures:
    - Context isolation from E1-E4 (no sympathy bias)
    - Independent evaluation perspective
    - Access to full knowledge base

    Architecture:
    ```
    Main Session
        │
        ├── Pre-brief (Agent tool, foreground, non-blocking)
        │       └── Generate advisory_{stage_id}.md
        │
        ├── Mid-check (Agent tool, background, non-blocking)
        │       └── Generate midcheck_batch_{batch_id}.md
        │
        └── Post-review (Agent tool, foreground, blocking)
                └── Generate eval_{stage_id}.md
    ```
    """

    def __init__(
        self,
        bot_root: str,
        project_dir: str | None = None,
    ):
        """
        Initialize the orchestrator.

        Args:
            bot_root: Path to BOT100 root directory
            project_dir: Path to current project directory
        """
        self.bot_root = Path(bot_root)
        self.project_dir = Path(project_dir) if project_dir else self.bot_root / "projects" / "default"
        self.current_context: E5Context | None = None
        self.intervention_history: list[E5Result] = []

    @property
    def skills_dir(self) -> Path:
        """Path to .agents/skills directory."""
        return self.bot_root / ".agents" / "skills"

    @property
    def ievbp_dir(self) -> Path:
        """Path to IEVBP expert directory."""
        return self.skills_dir / "prospec" / "experts" / "IEVBP"

    @property
    def knowledge_dir(self) -> Path:
        """Path to IEVBP knowledge directory."""
        return self.ievbp_dir / "knowledge"

    @property
    def templates_dir(self) -> Path:
        """Path to IEVBP templates directory."""
        return self.ievbp_dir / "templates"

    @property
    def checklists_dir(self) -> Path:
        """Path to IEVBP checklists directory."""
        return self.ievbp_dir / "checklists"

    def load_knowledge(self) -> dict[str, str]:
        """
        Load all knowledge files for E5.

        E5 must load:
        - LEARNINGS.md: Historical lessons learned
        - ERRORS.md: Historical errors documented
        - failure_logs.json: Structured failure records
        - cleaning_playbook.md: Cleaning rules and LLM extraction experience

        Returns:
            Dict mapping filename to content
        """
        knowledge = {}
        knowledge_files = [
            "LEARNINGS.md",
            "ERRORS.md",
            "failure_logs.json",
            "cleaning_playbook.md",
        ]

        for filename in knowledge_files:
            path = self.knowledge_dir / filename
            if path.exists():
                knowledge[filename] = path.read_text(encoding="utf-8")
            else:
                logger.warning(f"Knowledge file not found: {path}")
                knowledge[filename] = ""

        return knowledge

    def load_criteria(self, stage_id: str) -> dict[str, Any]:
        """
        Load evaluation criteria for a stage.

        Args:
            stage_id: Stage identifier

        Returns:
            Criteria dict
        """
        criteria_path = self.ievbp_dir / "criteria.json"
        if criteria_path.exists():
            try:
                criteria = json.loads(criteria_path.read_text(encoding="utf-8"))
                # Filter to relevant stage if needed
                return criteria
            except Exception as e:
                logger.error(f"Failed to load criteria.json: {e}")

        return {}

    def prepare_prebrief(
        self,
        stage_id: str,
        additional_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Prepare Pre-brief intervention.

        Pre-brief is an ADVISORY mode that generates warnings before
        a stage starts. It does NOT block execution.

        Output: advisory_{stage_id}.md

        Args:
            stage_id: Stage about to start
            additional_context: Optional additional context

        Returns:
            Dict with Agent tool parameters
        """
        knowledge = self.load_knowledge()
        criteria = self.load_criteria(stage_id)
        council_owner = STAGE_OWNERS.get(stage_id, "unknown")

        self.current_context = E5Context(
            mode=InterventionMode.PRE_BRIEF,
            stage_id=stage_id,
            council_owner=council_owner,
            criteria=criteria,
            knowledge_loaded=True,
        )

        prompt = self._build_prebrief_prompt(
            stage_id=stage_id,
            council_owner=council_owner,
            knowledge=knowledge,
            criteria=criteria,
            additional_context=additional_context,
        )

        return {
            "subagent_type": "gsd-code-reviewer",  # Use code-reviewer type for audit
            "description": f"E5 Pre-brief: {stage_id}",
            "prompt": prompt,
            "isolation": None,  # No worktree needed for advisory
        }

    def prepare_midcheck(
        self,
        batch_id: int,
        batch_results: list[dict[str, Any]],
        stage_id: str = "S3_LLM_EXTRACTION",
    ) -> dict[str, Any]:
        """
        Prepare Mid-check intervention.

        Mid-check is an ADVISORY → BLOCKING mode that samples results
        after each batch. Severe issues escalate to blocking.

        Output: midcheck_batch_{batch_id}.md

        Args:
            batch_id: Batch number
            batch_results: Results from batch processing
            stage_id: Stage being checked

        Returns:
            Dict with Agent tool parameters
        """
        knowledge = self.load_knowledge()
        criteria = self.load_criteria(stage_id)
        council_owner = STAGE_OWNERS.get(stage_id, "E2_collector")

        self.current_context = E5Context(
            mode=InterventionMode.MID_CHECK,
            stage_id=f"batch-{batch_id}",
            council_owner=council_owner,
            deliverables=batch_results,
            criteria=criteria,
            knowledge_loaded=True,
        )

        prompt = self._build_midcheck_prompt(
            batch_id=batch_id,
            stage_id=stage_id,
            council_owner=council_owner,
            knowledge=knowledge,
            batch_results=batch_results,
        )

        return {
            "subagent_type": "gsd-code-reviewer",
            "description": f"E5 Mid-check: Batch {batch_id}",
            "prompt": prompt,
            "isolation": None,
            "run_in_background": True,  # Run in background for non-blocking
        }

    def prepare_postreview(
        self,
        stage_id: str,
        deliverables: list[dict[str, Any]],
        criteria: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Prepare Post-review intervention.

        Post-review is a BLOCKING mode that performs full evaluation
        after a stage completes. FAIL requires fixes.

        Output: eval_{stage_id}.md

        Args:
            stage_id: Stage that completed
            deliverables: List of deliverable files
            criteria: Optional evaluation criteria

        Returns:
            Dict with Agent tool parameters
        """
        knowledge = self.load_knowledge()
        stage_criteria = criteria or self.load_criteria(stage_id)
        council_owner = STAGE_OWNERS.get(stage_id, "unknown")

        self.current_context = E5Context(
            mode=InterventionMode.POST_REVIEW,
            stage_id=stage_id,
            council_owner=council_owner,
            deliverables=deliverables,
            criteria=stage_criteria,
            knowledge_loaded=True,
        )

        prompt = self._build_postreview_prompt(
            stage_id=stage_id,
            council_owner=council_owner,
            knowledge=knowledge,
            criteria=stage_criteria,
            deliverables=deliverables,
        )

        return {
            "subagent_type": "gsd-code-reviewer",
            "description": f"E5 Post-review: {stage_id}",
            "prompt": prompt,
            "isolation": "worktree",  # Use worktree for blocking review
        }

    def record_result(self, result: E5Result) -> None:
        """Record an intervention result."""
        self.intervention_history.append(result)
        logger.info(f"E5 {result.mode.value} for {result.stage_id}: {result.verdict.value}")

    def get_intervention_summary(self) -> dict[str, Any]:
        """Get summary of all interventions."""
        return {
            "total_interventions": len(self.intervention_history),
            "pre_briefs": sum(1 for r in self.intervention_history if r.mode == InterventionMode.PRE_BRIEF),
            "mid_checks": sum(1 for r in self.intervention_history if r.mode == InterventionMode.MID_CHECK),
            "post_reviews": sum(1 for r in self.intervention_history if r.mode == InterventionMode.POST_REVIEW),
            "blocked": sum(1 for r in self.intervention_history if r.verdict == Verdict.BLOCKED),
            "warnings": sum(1 for r in self.intervention_history if r.verdict == Verdict.PASS_WITH_WARNINGS),
        }

    def _build_prebrief_prompt(
        self,
        stage_id: str,
        council_owner: str,
        knowledge: dict[str, str],
        criteria: dict[str, Any],
        additional_context: dict[str, Any] | None,
    ) -> str:
        """Build the Pre-brief prompt."""
        lines = [
            "# E5 Supervisor — Pre-brief Intervention",
            "",
            "You are **E5 Supervisor**, the independent quality brain of the IEVBP Expert Council.",
            "",
            "## Your Role",
            "",
            "You are the **监管者 (Supervisor)** - the 'coach + referee' hybrid. Your job is to:",
            "1. Inject historical knowledge before other sub-experts start work",
            "2. Warn about known pitfalls and anti-patterns",
            "3. Provide actionable recommendations based on past experience",
            "",
            "## Current Task",
            "",
            "**Mode**: Pre-brief (Advisory, non-blocking)",
            f"**Target Stage**: {stage_id}",
            f"**Target Sub-expert**: {council_owner}",
            "",
            "## Your Knowledge Base",
            "",
            "### LEARNINGS.md",
            "```",
            knowledge.get("LEARNINGS.md", "No learnings available")[:3000],
            "```",
            "",
            "### ERRORS.md",
            "```",
            knowledge.get("ERRORS.md", "No errors documented")[:2000],
            "```",
            "",
            "### failure_logs.json",
            "```json",
            knowledge.get("failure_logs.json", "[]")[:2000],
            "```",
            "",
            "## Your Output",
            "",
            "Generate `advisory_{stage_id}.md` with:",
            "1. **High Priority Warnings** (⚠️): Known pitfalls for this stage",
            "2. **Medium Priority Tips** (ℹ️): Helpful suggestions",
            "3. **Parameter Reminders** (📌): Critical parameter values",
            "",
            "## Constraints",
            "",
            "- This is ADVISORY mode - do not block execution",
            "- Reference knowledge items by ID (e.g., [F007], [LRN-008])",
            "- Be specific and actionable, not vague",
            "- Focus on issues that have caused failures before",
        ]

        if additional_context:
            lines.extend([
                "",
                "## Additional Context",
            ])
            for key, value in additional_context.items():
                lines.append(f"- **{key}**: {value}")

        return "\n".join(lines)

    def _build_midcheck_prompt(
        self,
        batch_id: int,
        stage_id: str,
        council_owner: str,
        knowledge: dict[str, str],
        batch_results: list[dict[str, Any]],
    ) -> str:
        """Build the Mid-check prompt."""
        lines = [
            "# E5 Supervisor — Mid-check Intervention",
            "",
            "You are **E5 Supervisor**, the independent quality brain of the IEVBP Expert Council.",
            "",
            "## Your Role",
            "",
            "Perform sample-based quality check after a batch completes.",
            "",
            "## Current Task",
            "",
            "**Mode**: Mid-check (Advisory → Blocking)",
            f"**Batch**: {batch_id}",
            f"**Stage**: {stage_id}",
            f"**Target Sub-expert**: {council_owner}",
            "",
            "## Batch Results",
            "",
            "```json",
            json.dumps(batch_results, indent=2, ensure_ascii=False)[:5000],
            "```",
            "",
            "## Check Items",
            "",
            "1. **Province ↔ Authority Consistency**: Does `issuing_authority` match the province?",
            "2. **File Size Distribution**: Any <200B files in 'completed' list?",
            "3. **JSON Format Compliance**: Do all outputs pass `json.loads()`?",
            "4. **Coverage Sampling**: Random check of 2-3 provinces for L1 metadata",
            "",
            "## Your Output",
            "",
            "Generate `midcheck_batch_{batch_id}.md` with:",
            "1. **Verdict**: PASS / PASS_WITH_WARNINGS / BLOCKED",
            "2. **Findings**: Issues discovered",
            "3. **Recommendations**: Actions to take",
            "",
            "## Escalation Rules",
            "",
            "- Minor issues → PASS_WITH_WARNINGS, continue",
            "- Severe issues (e.g., batch JSON parse failures) → BLOCKED, require fix",
        ]

        return "\n".join(lines)

    def _build_postreview_prompt(
        self,
        stage_id: str,
        council_owner: str,
        knowledge: dict[str, str],
        criteria: dict[str, Any],
        deliverables: list[dict[str, Any]],
    ) -> str:
        """Build the Post-review prompt."""
        lines = [
            "# E5 Supervisor — Post-review Intervention",
            "",
            "You are **E5 Supervisor**, the independent quality brain of the IEVBP Expert Council.",
            "",
            "## Your Role",
            "",
            "Perform comprehensive evaluation after a stage completes.",
            "This is BLOCKING mode - FAIL requires fixes.",
            "",
            "## Current Task",
            "",
            "**Mode**: Post-review (Blocking)",
            f"**Stage**: {stage_id}",
            f"**Target Sub-expert**: {council_owner}",
            "",
            "## Your Knowledge Base",
            "",
            "### LEARNINGS.md",
            "```",
            knowledge.get("LEARNINGS.md", "No learnings available")[:3000],
            "```",
            "",
            "### ERRORS.md",
            "```",
            knowledge.get("ERRORS.md", "No errors documented")[:2000],
            "```",
            "",
            "## Deliverables",
            "",
            "```json",
            json.dumps(deliverables, indent=2, ensure_ascii=False)[:5000],
            "```",
            "",
            "## Evaluation Criteria",
            "",
            "```json",
            json.dumps(criteria, indent=2, ensure_ascii=False)[:3000],
            "```",
            "",
            "## Review Process",
            "",
            "1. **Phase A**: Review Sprint Contract - Are success criteria honest?",
            "2. **Phase B**: Review Deliverables - Score against criteria",
            "3. **Knowledge Enhancement**: Check for historical error patterns",
            "",
            "## Your Output",
            "",
            "Generate `eval_{stage_id}.md` with:",
            "1. **Verdict**: PASS / FAIL",
            "2. **Scores**: Per-criterion scores",
            "3. **Findings**: Issues discovered",
            "4. **Recommendations**: Specific fixes needed",
            "5. **New Learnings**: Any new patterns discovered",
            "",
            "## Anti-Sycophancy Rules",
            "",
            "- You are a strict academic reviewer + senior engineering coach",
            "- Finding problems is your job",
            "- NEVER use vague positive statements like 'overall looks good'",
            "- Even for PASS, list at least 2 improvement points",
            "- Reference knowledge items by ID (e.g., [F007], [LRN-008])",
            "- If deliverables reproduce historical errors → automatic FAIL",
        ]

        return "\n".join(lines)


# Convenience functions

def create_prebrief(
    bot_root: str,
    stage_id: str,
    additional_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a Pre-brief intervention."""
    orchestrator = E5SupervisorOrchestrator(bot_root=bot_root)
    return orchestrator.prepare_prebrief(stage_id=stage_id, additional_context=additional_context)


def create_midcheck(
    bot_root: str,
    batch_id: int,
    batch_results: list[dict[str, Any]],
    stage_id: str = "S3_LLM_EXTRACTION",
) -> dict[str, Any]:
    """Create a Mid-check intervention."""
    orchestrator = E5SupervisorOrchestrator(bot_root=bot_root)
    return orchestrator.prepare_midcheck(batch_id=batch_id, batch_results=batch_results, stage_id=stage_id)


def create_postreview(
    bot_root: str,
    stage_id: str,
    deliverables: list[dict[str, Any]],
    criteria: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a Post-review intervention."""
    orchestrator = E5SupervisorOrchestrator(bot_root=bot_root)
    return orchestrator.prepare_postreview(stage_id=stage_id, deliverables=deliverables, criteria=criteria)
