"""
BOT100 Harness — Standalone Subagent Simulator

Simulates subagent fission when running outside Claude Code environment.
Uses Python asyncio for parallel execution with LLM backend via OpenRouter/ModelArts.

Usage:
    simulator = StandaloneSubagentSimulator(llm_config={...})
    result = await simulator.spawn(task="...", context={...})
    results = await simulator.spawn_batch(tasks=[...])
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

logger = logging.getLogger("BOT100_StandaloneSubagent")


class SubagentType(StrEnum):
    """Types of subagents that can be spawned."""
    E2_COLLECTOR = "e2_collector"
    E5_SUPERVISOR = "e5_supervisor"
    GENERAL_PURPOSE = "general_purpose"


@dataclass
class SubagentTask:
    """A task to be executed by a subagent."""
    task_id: str
    task_type: SubagentType
    prompt: str
    context: dict[str, Any] = field(default_factory=dict)
    role_definition: str | None = None
    timeout_seconds: int = 300


@dataclass
class SubagentResult:
    """Result from a subagent execution."""
    task_id: str
    success: bool
    response: str
    duration_ms: int
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class LLMBackend:
    """
    Abstract LLM backend for subagent execution.

    Supports multiple providers:
    - OpenRouter (multi-model access)
    - ModelArts MaaS (DeepSeek, etc.)
    - Direct Anthropic API
    - OpenAI-compatible APIs
    """

    def __init__(
        self,
        api_type: str = "openai",
        api_key: str | None = None,
        base_url: str | None = None,
        model: str = "deepseek/deepseek-chat",
        max_tokens: int = 4096,
        temperature: float = 0.05,
    ):
        """
        Initialize LLM backend.

        Args:
            api_type: "openai", "anthropic", or "openrouter"
            api_key: API key for the provider
            base_url: Base URL for the API
            model: Model identifier
            max_tokens: Maximum tokens in response
            temperature: Sampling temperature
        """
        self.api_type = api_type
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature

    async def call(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
    ) -> str:
        """
        Call the LLM API.

        Args:
            messages: List of message dicts with 'role' and 'content'
            system_prompt: Optional system prompt

        Returns:
            Response text
        """

        if self.api_type == "openai" or self.api_type == "openrouter":
            return await self._call_openai_compatible(messages, system_prompt)
        elif self.api_type == "anthropic":
            return await self._call_anthropic(messages, system_prompt)
        else:
            raise ValueError(f"Unknown API type: {self.api_type}")

    async def _call_openai_compatible(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
    ) -> str:
        """Call OpenAI-compatible API (OpenAI, OpenRouter, ModelArts)."""
        import httpx

        url = (self.base_url or "https://api.openai.com") + "/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        # Build message list
        full_messages = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        body = {
            "model": self.model,
            "messages": full_messages,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
        }

        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(url, headers=headers, json=body)
            response.raise_for_status()
            data = response.json()

        return data["choices"][0]["message"]["content"]

    async def _call_anthropic(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
    ) -> str:
        """Call Anthropic API."""
        import httpx

        url = (self.base_url or "https://api.anthropic.com") + "/v1/messages"
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

        body = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": messages,
        }
        if system_prompt:
            body["system"] = system_prompt

        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(url, headers=headers, json=body)
            response.raise_for_status()
            data = response.json()

        # Extract text from content blocks
        text_blocks = [
            block["text"]
            for block in data.get("content", [])
            if block.get("type") == "text"
        ]
        return "\n".join(text_blocks)


class StandaloneSubagentSimulator:
    """
    Simulates subagent fission for standalone execution.

    When BOT100 runs outside Claude Code (e.g., as a Telegram bot,
    MCP server, or CLI tool), this class provides the subagent
    orchestration capability using asyncio for parallelism.

    Architecture:
    ```
    Main Process
        │
        ├── asyncio Task 1 (E2 Batch 1)
        │       └── LLM call → process → return
        │
        ├── asyncio Task 2 (E2 Batch 2)
        │       └── LLM call → process → return
        │
        └── asyncio Task N
                └── LLM call → process → return
    ```

    Key differences from Claude Code Agent tool:
    - No git worktree isolation (same process)
    - Uses asyncio for parallelism instead of separate processes
    - LLM calls are stateless (no session continuity)
    """

    def __init__(
        self,
        llm_config: dict[str, Any] | None = None,
        bot_root: str | None = None,
        max_concurrent: int = 5,
    ):
        """
        Initialize the simulator.

        Args:
            llm_config: LLM configuration dict with keys:
                - api_type: "openai", "anthropic", "openrouter"
                - api_key: API key
                - base_url: Optional base URL
                - model: Model identifier
                - max_tokens: Maximum tokens
                - temperature: Sampling temperature
            bot_root: Path to BOT100 root (for loading role definitions)
            max_concurrent: Maximum concurrent subagent tasks
        """
        self.llm_config = llm_config or {}
        self.bot_root = Path(bot_root) if bot_root else None
        self.max_concurrent = max_concurrent
        self.results: list[SubagentResult] = []
        self._semaphore: asyncio.Semaphore | None = None

        # Initialize LLM backend
        self.llm_backend = LLMBackend(
            api_type=self.llm_config.get("api_type", "openai"),
            api_key=self.llm_config.get("api_key"),
            base_url=self.llm_config.get("base_url"),
            model=self.llm_config.get("model", "deepseek/deepseek-chat"),
            max_tokens=self.llm_config.get("max_tokens", 4096),
            temperature=self.llm_config.get("temperature", 0.05),
        )

    async def spawn(
        self,
        task: str,
        context: dict[str, Any] | None = None,
        role_definition: str | None = None,
        task_id: str | None = None,
    ) -> SubagentResult:
        """
        Spawn a single subagent task.

        Args:
            task: The task prompt
            context: Additional context
            role_definition: Optional role definition to inject as system prompt
            task_id: Optional task identifier

        Returns:
            SubagentResult with response
        """
        task_id = task_id or f"task-{int(time.time() * 1000)}"
        context = context or {}

        logger.info(f"Spawning subagent: {task_id}")

        start_time = time.monotonic()

        try:
            # Build messages
            messages = [{"role": "user", "content": task}]

            # Add context as additional user message if provided
            if context:
                context_str = json.dumps(context, indent=2, ensure_ascii=False)
                messages.insert(0, {
                    "role": "user",
                    "content": f"Context:\n```\n{context_str}\n```\n\n{task}"
                })

            # Call LLM
            response = await self.llm_backend.call(
                messages=messages,
                system_prompt=role_definition,
            )

            duration_ms = int((time.monotonic() - start_time) * 1000)

            result = SubagentResult(
                task_id=task_id,
                success=True,
                response=response,
                duration_ms=duration_ms,
            )

            logger.info(f"Subagent {task_id} completed in {duration_ms}ms")
            return result

        except Exception as e:
            duration_ms = int((time.monotonic() - start_time) * 1000)
            logger.error(f"Subagent {task_id} failed: {e}", exc_info=True)

            return SubagentResult(
                task_id=task_id,
                success=False,
                response="",
                duration_ms=duration_ms,
                error=str(e),
            )

    async def spawn_batch(
        self,
        tasks: list[SubagentTask],
    ) -> list[SubagentResult]:
        """
        Spawn multiple subagent tasks in parallel.

        Uses asyncio.Semaphore to limit concurrency.

        Args:
            tasks: List of SubagentTask objects

        Returns:
            List of SubagentResult objects (in same order as tasks)
        """
        self._semaphore = asyncio.Semaphore(self.max_concurrent)

        async def bounded_spawn(task: SubagentTask) -> SubagentResult:
            async with self._semaphore:
                return await self.spawn(
                    task=task.prompt,
                    context=task.context,
                    role_definition=task.role_definition,
                    task_id=task.task_id,
                )

        logger.info(f"Spawning {len(tasks)} subagent tasks (max {self.max_concurrent} concurrent)")

        results = await asyncio.gather(*[bounded_spawn(t) for t in tasks])
        self.results.extend(results)

        successful = sum(1 for r in results if r.success)
        logger.info(f"Batch completed: {successful}/{len(results)} successful")

        return results

    async def spawn_e2_batch(
        self,
        batch_id: int,
        provinces: list[str],
        scope_report: str | None = None,
        output_dir: str | None = None,
    ) -> SubagentResult:
        """
        Spawn E2 Collector for a batch of provinces.

        Convenience method for E2 batch processing.

        Args:
            batch_id: Batch number
            provinces: List of provinces to process
            scope_report: Path to scope report
            output_dir: Output directory

        Returns:
            SubagentResult
        """
        # Load E2 role definition
        role_definition = None
        if self.bot_root:
            role_path = (
                self.bot_root / ".agents" / "skills" / "prospec" /
                "experts" / "IEVBP" / "council" / "E2_collector.md"
            )
            if role_path.exists():
                role_definition = role_path.read_text(encoding="utf-8")

        task = f"""Execute E2 Collector batch {batch_id}.

Provinces: {', '.join(provinces)}

Tasks:
1. S1_SCRAPING: Fetch policy documents
2. S2_CLEANING: Clean and standardize content
3. S3_LLM_EXTRACTION: Extract structured fields

Scope Report: {scope_report or 'Not provided'}
Output Directory: {output_dir or 'data/'}

Complete all provinces and report results.
"""

        return await self.spawn(
            task=task,
            task_id=f"e2-batch-{batch_id}",
            role_definition=role_definition,
            context={
                "batch_id": batch_id,
                "provinces": provinces,
                "scope_report": scope_report,
                "output_dir": output_dir,
            },
        )

    async def spawn_e5_supervisor(
        self,
        mode: str,
        stage_id: str,
        deliverables: list[dict[str, Any]] | None = None,
    ) -> SubagentResult:
        """
        Spawn E5 Supervisor for an intervention.

        Convenience method for E5 interventions.

        Args:
            mode: "pre_brief", "mid_check", or "post_review"
            stage_id: Stage being supervised
            deliverables: List of deliverables to review

        Returns:
            SubagentResult
        """
        # Load E5 role definition
        role_definition = None
        if self.bot_root:
            role_path = (
                self.bot_root / ".agents" / "skills" / "prospec" /
                "experts" / "IEVBP" / "council" / "E5_supervisor.md"
            )
            if role_path.exists():
                role_definition = role_path.read_text(encoding="utf-8")

        # Load knowledge
        knowledge = {}
        if self.bot_root:
            knowledge_dir = (
                self.bot_root / ".agents" / "skills" / "prospec" /
                "experts" / "IEVBP" / "knowledge"
            )
            for filename in ["LEARNINGS.md", "ERRORS.md"]:
                path = knowledge_dir / filename
                if path.exists():
                    knowledge[filename] = path.read_text(encoding="utf-8")[:2000]

        task = f"""Execute E5 Supervisor {mode}.

Mode: {mode}
Stage: {stage_id}

Deliverables:
{json.dumps(deliverables or [], indent=2, ensure_ascii=False)}

Knowledge:
{json.dumps(knowledge, indent=2, ensure_ascii=False)}

Generate appropriate output:
- pre_brief: advisory_{stage_id}.md
- mid_check: midcheck_batch_X.md
- post_review: eval_{stage_id}.md
"""

        return await self.spawn(
            task=task,
            task_id=f"e5-{mode}-{stage_id}",
            role_definition=role_definition,
            context={
                "mode": mode,
                "stage_id": stage_id,
                "deliverables": deliverables,
            },
        )

    def get_stats(self) -> dict[str, Any]:
        """Get statistics about executed tasks."""
        if not self.results:
            return {"total": 0}

        successful = sum(1 for r in self.results if r.success)
        total_duration = sum(r.duration_ms for r in self.results)
        avg_duration = total_duration / len(self.results)

        return {
            "total": len(self.results),
            "successful": successful,
            "failed": len(self.results) - successful,
            "success_rate": successful / len(self.results),
            "total_duration_ms": total_duration,
            "avg_duration_ms": avg_duration,
        }


# Convenience functions

async def run_e2_batches(
    bot_root: str,
    llm_config: dict[str, Any],
    batches: list[list[str]],
    scope_report: str | None = None,
    output_dir: str | None = None,
) -> list[SubagentResult]:
    """
    Run E2 Collector batches in parallel.

    Args:
        bot_root: Path to BOT100 root
        llm_config: LLM configuration
        batches: List of province batches
        scope_report: Path to scope report
        output_dir: Output directory

    Returns:
        List of results
    """
    simulator = StandaloneSubagentSimulator(
        llm_config=llm_config,
        bot_root=bot_root,
        max_concurrent=3,  # Limit concurrent batches
    )

    tasks = [
        SubagentTask(
            task_id=f"e2-batch-{i+1}",
            task_type=SubagentType.E2_COLLECTOR,
            prompt=f"Process batch {i+1}: {', '.join(provinces)}",
            context={
                "batch_id": i + 1,
                "provinces": provinces,
            },
        )
        for i, provinces in enumerate(batches)
    ]

    return await simulator.spawn_batch(tasks)


# CLI interface for testing

async def main():
    """Test the simulator."""
    import os

    # Example LLM config (use environment variables in production)
    llm_config = {
        "api_type": "openai",
        "api_key": os.environ.get("OPENAI_API_KEY", "test-key"),
        "base_url": os.environ.get("OPENAI_BASE_URL"),
        "model": "deepseek/deepseek-chat",
        "max_tokens": 4096,
        "temperature": 0.05,
    }

    simulator = StandaloneSubagentSimulator(llm_config=llm_config)

    # Test single spawn
    result = await simulator.spawn(
        task="What is 2+2?",
        task_id="test-1",
    )
    print(f"Result: {result.success}, Response: {result.response[:100]}")

    # Test batch spawn
    tasks = [
        SubagentTask(
            task_id=f"test-{i}",
            task_type=SubagentType.GENERAL_PURPOSE,
            prompt=f"What is {i}+{i}?",
        )
        for i in range(3)
    ]

    results = await simulator.spawn_batch(tasks)
    for r in results:
        print(f"{r.task_id}: {r.success}")

    print(f"Stats: {simulator.get_stats()}")


if __name__ == "__main__":
    asyncio.run(main())
