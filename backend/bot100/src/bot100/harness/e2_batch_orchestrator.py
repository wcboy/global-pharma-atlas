"""
BOT100 Harness — E2 Batch Orchestrator

Orchestrates E2 Collector's province-level parallel batch processing
using Claude Code's Agent tool for True Fission execution.

Usage:
    orchestrator = E2BatchOrchestrator(bot_root="/path/to/BOT100")
    orchestrator.prepare_batch_spawn(batch_id=1, provinces=["北京", "天津", "河北"])
    # Returns prompt for Agent tool invocation
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger("BOT100_E2Batch")


@dataclass
class BatchConfig:
    """Configuration for a batch of provinces."""
    batch_id: int
    provinces: list[str]
    max_concurrent_crawl: int = 5
    inter_request_delay_sec: float = 3.0
    llm_model: str = "deepseek-v3.2"
    llm_max_tokens: int = 4096
    llm_temperature: float = 0.05
    content_truncation_chars: int = 20000


@dataclass
class BatchResult:
    """Result of a batch execution."""
    batch_id: int
    provinces_processed: list[str]
    successful: list[str]
    failed: list[str]
    needs_manual_review: list[str]
    extraction_coverage: dict[str, float] = field(default_factory=dict)
    policy_fields_path: str | None = None
    midcheck_triggered: bool = False


# Default batch configuration (6 batches for 31 provinces + 兵团)
DEFAULT_BATCHES = [
    ["北京", "天津", "河北", "山西", "内蒙古", "辽宁"],
    ["吉林", "黑龙江", "上海", "江苏", "浙江", "安徽"],
    ["福建", "江西", "山东", "河南", "湖北", "湖南"],
    ["广东", "广西", "海南", "重庆", "四川", "贵州"],
    ["云南", "西藏", "陕西", "甘肃", "青海", "宁夏"],
    ["新疆", "兵团"],
]


class E2BatchOrchestrator:
    """
    Orchestrates E2 Collector's batch processing using True Fission.

    True Fission means spawning independent subagents via Claude Code's
    Agent tool, providing context isolation and parallel execution.

    Architecture:
    ```
    E2_Orchestrator (main session)
        │
        ├── Agent tool → Batch 1 Subagent
        │       └── asyncio crawl (5 concurrent) + serial clean + serial LLM
        │
        ├── Agent tool → Batch 2 Subagent
        │       └── ...
        │
        └── Agent tool → Batch N Subagent
                └── ...
    ```

    Each batch is processed sequentially (Batch 1 → Batch 2 → ...),
    with E5 Mid-check triggered after each batch completion.
    """

    def __init__(
        self,
        bot_root: str,
        batches: list[list[str]] | None = None,
        project_dir: str | None = None,
    ):
        """
        Initialize the orchestrator.

        Args:
            bot_root: Path to BOT100 root directory
            batches: Custom batch configuration (default: 6 batches)
            project_dir: Path to current project directory
        """
        self.bot_root = Path(bot_root)
        self.batches = batches or DEFAULT_BATCHES
        self.project_dir = Path(project_dir) if project_dir else self.bot_root / "projects" / "default"
        self.current_batch: int | None = None
        self.completed_batches: list[BatchResult] = []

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

    def get_batch_config(self, batch_id: int) -> BatchConfig:
        """Get configuration for a specific batch."""
        if batch_id < 1 or batch_id > len(self.batches):
            raise ValueError(f"Invalid batch_id: {batch_id}. Must be 1-{len(self.batches)}")

        return BatchConfig(
            batch_id=batch_id,
            provinces=self.batches[batch_id - 1],
        )

    def prepare_batch_spawn(
        self,
        batch_id: int,
        scope_report_path: str | None = None,
        output_directory: str | None = None,
        procurement_type: str | None = None,
    ) -> dict[str, Any]:
        """
        Prepare the spawn prompt for a batch subagent.

        This returns a dict containing:
        - prompt: The full prompt to pass to Agent tool
        - batch_config: The batch configuration
        - context: Additional context for the subagent

        Args:
            batch_id: Batch number (1-6)
            scope_report_path: Path to E1's scope report
            output_directory: Where to write outputs
            procurement_type: Type of procurement (for search strategy)

        Returns:
            Dict with prompt and configuration
        """
        config = self.get_batch_config(batch_id)

        # Load template
        template_path = self.templates_dir / "e2_spawn.md"
        if template_path.exists():
            template = template_path.read_text(encoding="utf-8")
        else:
            template = self._get_default_template()

        # Load knowledge files
        cleaning_playbook = self._load_knowledge_file("cleaning_playbook.md")
        decision_functions_doc = self._get_decision_functions_doc()

        # Format prompt
        prompt = self._format_prompt(
            template=template,
            batch_id=batch_id,
            provinces=config.provinces,
            scope_report_path=scope_report_path or "",
            output_directory=output_directory or str(self.project_dir / "data"),
            cleaning_playbook_content=cleaning_playbook[:5000] if cleaning_playbook else "Not available",
            decision_functions_docstring=decision_functions_doc[:3000] if decision_functions_doc else "Not available",
            procurement_type=procurement_type,
        )

        self.current_batch = batch_id

        return {
            "prompt": prompt,
            "batch_config": config,
            "context": {
                "batch_id": batch_id,
                "provinces": config.provinces,
                "scope_report_path": scope_report_path,
                "output_directory": output_directory,
            },
        }

    def create_agent_tool_call(
        self,
        batch_id: int,
        scope_report_path: str | None = None,
        output_directory: str | None = None,
        procurement_type: str | None = None,
    ) -> dict[str, Any]:
        """
        Create the parameters for Claude Code Agent tool invocation.

        This returns the exact parameters to pass to the Agent tool:

        ```python
        Agent(
            subagent_type="general-purpose",
            description="E2 Batch 1 爬取",
            prompt=...,
            isolation="worktree"  # Optional: isolate in git worktree
        )
        ```

        Args:
            batch_id: Batch number
            scope_report_path: Path to scope report
            output_directory: Output directory
            procurement_type: Type of procurement

        Returns:
            Dict with Agent tool parameters
        """
        spawn_data = self.prepare_batch_spawn(
            batch_id=batch_id,
            scope_report_path=scope_report_path,
            output_directory=output_directory,
            procurement_type=procurement_type,
        )

        return {
            "subagent_type": "general-purpose",
            "description": f"E2 Batch {batch_id} 爬取 ({len(spawn_data['batch_config'].provinces)} provinces)",
            "prompt": spawn_data["prompt"],
            # Note: isolation="worktree" creates a git worktree for isolation
            # Set to None if you want to work in the same directory
            "isolation": None,  # Or "worktree" for full isolation
        }

    def should_trigger_midcheck(
        self,
        batch_result: BatchResult,
        deterministic: bool = True,
        sample_rate: float = 0.3,
    ) -> bool:
        """
        Determine if E5 Mid-check should be triggered after a batch.

        Mid-check is triggered when:
        - Any province failed extraction
        - Coverage is below threshold
        - Deterministic sampling for quality assurance (based on batch_id hash)

        Args:
            batch_result: Result of the batch execution
            deterministic: Use deterministic hash-based sampling (default: True)
                          If False, falls back to random sampling (not recommended for tests)
            sample_rate: Probability of sampling when using non-deterministic mode (default: 0.3)

        Returns:
            True if mid-check should be triggered
        """
        # Always trigger mid-check if any province failed
        if batch_result.failed:
            return True

        # Check coverage threshold
        avg_coverage = sum(batch_result.extraction_coverage.values()) / max(len(batch_result.extraction_coverage), 1)
        if avg_coverage < 0.8:  # 80% threshold
            return True

        # Quality assurance sampling
        if deterministic:
            # Use deterministic hash-based sampling for reproducible behavior
            # This ensures the same batch_id always produces the same decision
            batch_hash = hash(f"midcheck_batch_{batch_result.batch_id}")
            # Map hash to [0, 1) range and check against sample_rate
            # Using modulo to get a positive value, then divide by modulus
            normalized_hash = abs(batch_hash % 1000) / 1000.0
            return normalized_hash < sample_rate
        else:
            # Legacy random sampling (non-deterministic, not recommended for tests)
            import random
            return random.random() < sample_rate

    def trigger_midcheck(
        self,
        batch_result: BatchResult,
        runtime: Any | None = None,
        deterministic: bool = True,
    ) -> dict[str, Any]:
        """
        Explicitly trigger E5 Mid-check after batch completion.

        This method provides the explicit integration point between E2 batch
        processing and E5 Supervisor mid-check intervention.

        Args:
            batch_result: Result of the batch execution
            runtime: Optional HarnessRuntime instance for Agent tool invocation
            deterministic: Use deterministic hash-based sampling (default: True)

        Returns:
            Dict with midcheck trigger status and parameters
        """
        should_trigger = self.should_trigger_midcheck(batch_result, deterministic=deterministic)

        if not should_trigger:
            return {
                "triggered": False,
                "reason": "Mid-check not required (batch passed all thresholds)",
                "batch_id": batch_result.batch_id,
            }

        # Prepare midcheck parameters
        midcheck_params = {
            "triggered": True,
            "batch_id": batch_result.batch_id,
            "stage_id": "S3_LLM_EXTRACTION",  # Default stage for mid-check
            "batch_results": {
                "provinces_processed": batch_result.provinces_processed,
                "successful": batch_result.successful,
                "failed": batch_result.failed,
                "needs_manual_review": batch_result.needs_manual_review,
                "extraction_coverage": batch_result.extraction_coverage,
            },
            "trigger_reason": self._get_midcheck_trigger_reason(batch_result, deterministic=deterministic),
        }

        # If runtime is provided, prepare Agent tool call for E5 mid-check
        if runtime and hasattr(runtime, '_e5_supervisor_orchestrator'):
            e5_params = runtime.prepare_e5_intervention(
                mode="mid_check",
                stage_id="S3_LLM_EXTRACTION",
                batch_id=batch_result.batch_id,
                batch_results=[midcheck_params["batch_results"]],
            )
            midcheck_params["e5_agent_params"] = e5_params
            midcheck_params["e5_intervention_ready"] = True

        # Log trigger
        logger.info(
            f"[E2 Batch] Mid-check triggered for batch {batch_result.batch_id}: "
            f"{midcheck_params['trigger_reason']}"
        )

        return midcheck_params

    def _get_midcheck_trigger_reason(self, batch_result: BatchResult, deterministic: bool = True) -> str:
        """Get human-readable reason for mid-check trigger."""
        reasons = []

        if batch_result.failed:
            reasons.append(f"{len(batch_result.failed)} failed provinces")

        avg_coverage = sum(batch_result.extraction_coverage.values()) / max(len(batch_result.extraction_coverage), 1)
        if avg_coverage < 0.8:
            reasons.append(f"coverage {avg_coverage:.0%} < 80%")

        if not reasons:
            sampling_type = "deterministic" if deterministic else "random"
            reasons.append(f"{sampling_type} quality assurance sampling")

        return "; ".join(reasons)

    def execute_batch_with_midcheck(
        self,
        batch_id: int,
        execute_fn: Any,
        runtime: Any | None = None,
        deterministic: bool = True,
        **execute_kwargs,
    ) -> tuple[BatchResult, dict[str, Any] | None]:
        """
        Execute a batch and automatically trigger E5 mid-check if needed.

        This is the recommended entry point for batch execution, providing
        complete integration with E5 Supervisor mid-check intervention.

        Args:
            batch_id: Batch number (1-6)
            execute_fn: Function to execute the batch (returns BatchResult)
            runtime: Optional HarnessRuntime for E5 integration
            deterministic: Use deterministic hash-based sampling (default: True)
            **execute_kwargs: Additional arguments for execute_fn

        Returns:
            Tuple of (BatchResult, Optional[midcheck_result])
        """
        # Execute batch
        batch_result = execute_fn(batch_id=batch_id, **execute_kwargs)

        # Record result
        self.record_batch_result(batch_result)

        # Trigger mid-check with deterministic sampling
        midcheck_result = self.trigger_midcheck(batch_result, runtime, deterministic=deterministic)

        return batch_result, midcheck_result

    def record_batch_result(self, result: BatchResult) -> None:
        """Record a completed batch result."""
        self.completed_batches.append(result)
        logger.info(f"Batch {result.batch_id} completed: {len(result.successful)}/{len(result.provinces_processed)} successful")

    def get_progress(self) -> dict[str, Any]:
        """Get overall progress across all batches."""
        total_provinces = sum(len(b) for b in self.batches)
        processed_provinces = sum(len(r.provinces_processed) for r in self.completed_batches)
        successful_provinces = sum(len(r.successful) for r in self.completed_batches)

        return {
            "total_batches": len(self.batches),
            "completed_batches": len(self.completed_batches),
            "current_batch": self.current_batch,
            "total_provinces": total_provinces,
            "processed_provinces": processed_provinces,
            "successful_provinces": successful_provinces,
            "progress_pct": (processed_provinces / total_provinces * 100) if total_provinces > 0 else 0,
        }

    def _load_knowledge_file(self, filename: str) -> str:
        """Load a knowledge file."""
        path = self.knowledge_dir / filename
        if path.exists():
            return path.read_text(encoding="utf-8")
        return ""

    def _get_decision_functions_doc(self) -> str:
        """Get the docstring from decision_functions.py."""
        path = self.ievbp_dir / "scripts" / "decision_functions.py"
        if not path.exists():
            return ""

        content = path.read_text(encoding="utf-8")
        # Extract module docstring
        if '"""' in content:
            start = content.find('"""') + 3
            end = content.find('"""', start)
            return content[start:end].strip()
        return ""

    def _format_prompt(
        self,
        template: str,
        batch_id: int,
        provinces: list[str],
        scope_report_path: str,
        output_directory: str,
        cleaning_playbook_content: str,
        decision_functions_docstring: str,
        procurement_type: str | None,
    ) -> str:
        """Format the spawn prompt template."""
        # Replace placeholders
        prompt = template.replace("{batch_id}", str(batch_id))
        prompt = prompt.replace("{province_list}", ", ".join(provinces))
        prompt = prompt.replace("{scope_report_path}", scope_report_path)
        prompt = prompt.replace("{output_directory}", output_directory)
        prompt = prompt.replace("{cleaning_playbook_content}", cleaning_playbook_content)
        prompt = prompt.replace("{decision_functions_docstring}", decision_functions_docstring)

        # Add procurement type context
        if procurement_type:
            prompt += f"\n\n## Procurement Type: {procurement_type}\n"
            if "医疗器械" in procurement_type or "耗材" in procurement_type:
                prompt += "\n**Note**: Use ylqxzb.com platform for medical device policies.\n"

        return prompt

    def _get_default_template(self) -> str:
        """Get the default spawn template."""
        return """# E2 Collector Spawn Prompt

You are **E2 Collector**, an autonomous subagent of the IEVBP Expert Council.

## Your Identity

You are the **采集器 (Collector)** - the only sub-expert with province-level parallel fission capability.

## Your Mission

Execute the complete data collection pipeline for assigned provinces:
1. **S1_SCRAPING**: Fetch policy documents from provincial websites
2. **S2_CLEANING**: Clean and standardize HTML/Markdown content
3. **S3_LLM_EXTRACTION**: Extract structured fields using LLM

## Current Task

**Batch**: {batch_id}
**Provinces**: {province_list}
**Input**: {scope_report_path}
**Output**: {output_directory}

## Cleaning Playbook

{cleaning_playbook_content}

## Decision Functions

{decision_functions_docstring}

## Deliverables

After completing all provinces, output:
1. `data/raw/{province}/{province}.md` - Raw policy content
2. `policy_fields.json` - Structured extraction results
3. `policy_fields.csv` - Flat CSV export
4. `extraction_coverage.md` - Coverage matrix
"""


# Convenience function for quick batch spawn

def spawn_batch(
    bot_root: str,
    batch_id: int,
    provinces: list[str] | None = None,
    scope_report_path: str | None = None,
    output_directory: str | None = None,
) -> dict[str, Any]:
    """
    Convenience function to prepare a batch spawn.

    Args:
        bot_root: Path to BOT100 root
        batch_id: Batch number
        provinces: Optional custom province list
        scope_report_path: Path to scope report
        output_directory: Output directory

    Returns:
        Dict with Agent tool parameters
    """
    batches = [provinces] if provinces else None
    orchestrator = E2BatchOrchestrator(bot_root=bot_root, batches=batches)
    return orchestrator.create_agent_tool_call(
        batch_id=batch_id,
        scope_report_path=scope_report_path,
        output_directory=output_directory,
    )
