"""
BOT100 Harness — HarnessRuntime

The main orchestrator. Accepts a ticket (action + payload), classifies it,
routes to the correct executor, tracks the session, and returns HarnessResponse.
Supports multi-provider LLM with automatic fallback via LLMProviderRegistry.

Expert Council Integration:
    runtime = HarnessRuntime(data_dir="data/", api_config=None, council_mode="hybrid")
    runtime.enable_expert_council(expert_group="IEVBP")
    response = runtime.execute_council_stage("ticket_001", "S0_REQUIREMENT_DIALOGUE", {...})

Usage:
    runtime = HarnessRuntime(data_dir="data/", api_config=None)
    runtime.register_tool(ScrapePolicyTool(), ToolPermission("notify"))
    response = runtime.execute("ticket_001", "scrape_policy", {"url": "..."})
"""
from __future__ import annotations

import logging
from collections.abc import Generator
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .llm_provider import LLMProviderRegistry

from .e2_batch_orchestrator import E2BatchOrchestrator
from .e5_supervisor_orchestrator import E5SupervisorOrchestrator
from .executors import ActionClassifier, LLMDrivenExecutor, RuleBasedExecutor
from .models import HarnessResponse, ToolPermission, TurnContext
from .registry import ToolRegistry

# Resilience imports
from .resilience.circuit_breaker import CircuitBreaker, CircuitBreakerRegistry, CircuitOpenError
from .resilience.retry import RetryPolicy, with_retry

# Expert Council imports
from .role_switch_orchestrator import RoleSwitchOrchestrator
from .session_store import SessionStore
from .tools import BaseTool

logger = logging.getLogger("BOT100_Runtime")


class HarnessRuntime:
    """
    Dual-executor runtime with per-action granularity.

    - If api_config has a valid api_key AND the action is classified as "reasoning",
      the LLMDrivenExecutor handles it.
    - Otherwise, RuleBasedExecutor handles it.
    - All executions are traced via SessionStore.

    Expert Council Integration:
    - council_mode: "hybrid" enables Role-Switch + True Fission
    - Role-Switch: E1/E3/E4 (same session, context shared)
    - True Fission: E2/E5 (independent subagent, context isolated)
    """

    # Stage to execution mechanism mapping
    STAGE_MECHANISM = {
        "S0_REQUIREMENT_DIALOGUE": "role_switch",
        "S0_SCOPE_CONFIRMATION": "role_switch",
        "S1_SCRAPING": "true_fission",
        "S2_CLEANING": "true_fission",
        "S3_LLM_EXTRACTION": "true_fission",
        "S4_DATABASE_CONSTRUCTION": "role_switch",
        "S5_ITS_MODELING": "role_switch",
        "S6_VISUALIZATION": "role_switch",
        "S7_REPORT": "role_switch",
    }

    def __init__(
        self,
        data_dir: str = "data/",
        api_config: dict[str, Any] | None = None,
        classifier_overrides: dict | None = None,
        provider_registry: LLMProviderRegistry | None = None,
        council_mode: str | None = None,
        bot_root: str | None = None,
        enable_resilience: bool = True,
    ):
        self.registry = ToolRegistry()
        self.classifier = ActionClassifier(overrides=classifier_overrides)
        self.session_store = SessionStore(data_dir)
        self.provider_registry = provider_registry

        # Executors
        self.rule_executor = RuleBasedExecutor()
        self.llm_executor: LLMDrivenExecutor | None = None

        if api_config and api_config.get("api_key"):
            self.llm_executor = LLMDrivenExecutor(
                api_config, provider_registry=provider_registry
            )
            logger.info(
                f"LLM executor enabled: {self.llm_executor.provider_info}"
            )
        else:
            logger.info("LLM executor disabled — no API config. All actions route to rule-based.")

        # Resilience integration
        self.enable_resilience = enable_resilience
        self._circuit_breaker_registry: CircuitBreakerRegistry | None = None
        self._retry_policy: RetryPolicy | None = None

        if enable_resilience:
            self._circuit_breaker_registry = CircuitBreakerRegistry()
            self._retry_policy = RetryPolicy(
                max_attempts=3,
                base_delay=1.0,
                max_delay=60.0,
                exponential_base=2.0,
                jitter=True,
            )
            # Register circuit breakers for LLM and tool execution
            self._circuit_breaker_registry.register(
                "llm_executor",
                CircuitBreaker(name="llm_executor", failure_threshold=3, recovery_timeout=60.0),
            )
            self._circuit_breaker_registry.register(
                "tool_executor",
                CircuitBreaker(name="tool_executor", failure_threshold=5, recovery_timeout=30.0),
            )
            logger.info("Resilience enabled: CircuitBreaker + Retry")

        # Expert Council integration
        self.council_mode = council_mode
        self.bot_root = bot_root or "."
        self._role_switch_orchestrator: RoleSwitchOrchestrator | None = None
        self._e2_batch_orchestrator: E2BatchOrchestrator | None = None
        self._e5_supervisor_orchestrator: E5SupervisorOrchestrator | None = None
        self._current_expert_group: str | None = None

        if council_mode:
            logger.info(f"Expert Council mode enabled: {council_mode}")

    # ------------------------------------------------------------------
    #  Tool Registration (delegated to registry)
    # ------------------------------------------------------------------

    def register_tool(self, tool: BaseTool, permission: ToolPermission | None = None) -> None:
        """Register a tool with optional permission level."""
        self.registry.register(tool, permission)

    # ------------------------------------------------------------------
    #  Main Entry Point
    # ------------------------------------------------------------------

    def execute(
        self,
        ticket_id: str,
        action: str,
        payload: dict[str, Any],
        injected_context: str = "",
        context_trace: list[str] | None = None,
    ) -> HarnessResponse:
        """
        Process a single ticket.

        1. Classify action → deterministic or reasoning
        2. Pick executor (with fallback)
        3. Begin session trace
        4. Execute
        5. End session trace
        6. Return HarnessResponse
        """
        classification = self.classifier.classify(action)
        use_llm = (
            classification.executor_type == "reasoning"
            and self.llm_executor is not None
        )
        executor_label = "llm_driven" if use_llm else "rule_based"

        logger.info(
            f"[{ticket_id}] action={action} "
            f"classified={classification.executor_type} "
            f"executor={executor_label}"
        )

        # Match execute_stream: inject domain context when caller did not pass it
        if (
            not injected_context
            and hasattr(self, "context_router")
            and self.context_router
        ):
            logger.info(f"[{ticket_id}] Building dynamic context route (sync)...")
            ctx = self.context_router.resolve(action, payload)
            injected_context = ctx["payload"]
            if not context_trace:
                context_trace = ctx.get("trace", [])

        # Build turn context
        turn = TurnContext(
            ticket_id=ticket_id,
            action=action,
            payload=payload,
            injected_context=injected_context,
            context_trace=context_trace or [],
        )

        # Begin session
        session = self.session_store.begin(ticket_id, action, executor_label)

        # Execute
        try:
            if use_llm:
                # Apply resilience: circuit breaker + retry for LLM calls
                if self.enable_resilience and self._circuit_breaker_registry:
                    breaker = self._circuit_breaker_registry.get("llm_executor")
                    if breaker:
                        try:
                            results = breaker.call(
                                self._execute_with_retry,
                                self.llm_executor,
                                turn,
                                self.registry,
                            )
                        except CircuitOpenError as e:
                            logger.warning(f"[{ticket_id}] LLM circuit open: {e}")
                            # Fallback to rule-based executor
                            results = self.rule_executor.run(turn, self.registry)
                            executor_label = "rule_based (fallback)"
                    else:
                        results = self.llm_executor.run(turn, self.registry)
                else:
                    results = self.llm_executor.run(turn, self.registry)
            else:
                results = self.rule_executor.run(turn, self.registry)
        except Exception as e:
            logger.error(f"[{ticket_id}] Executor crashed: {e}", exc_info=True)
            self.session_store.end(session.session_id, "failed")
            return HarnessResponse(
                ticket_id=ticket_id,
                action=action,
                final_status="failed",
                executor_used=executor_label,
                session_id=session.session_id,
                system_error=str(e),
            )

        # Record each step in session trace
        for r in results:
            self.session_store.record_step(
                session_id=session.session_id,
                tool_name=r.tool_name,
                input_payload=payload if r.tool_name == action else {},
                output=r.output,
                status=r.status,
                duration_ms=r.duration_ms,
                error=r.error,
            )

        # Determine final status
        statuses = [r.status for r in results]
        if all(s == "success" for s in statuses):
            final_status = "success"
        elif any(s in ("success", "partial") for s in statuses):
            final_status = "partial"
        else:
            final_status = "failed"

        # End session
        self.session_store.end(session.session_id, final_status)

        return HarnessResponse(
            ticket_id=ticket_id,
            action=action,
            final_status=final_status,
            results=results,
            executor_used=executor_label,
            session_id=session.session_id,
        )

    def _execute_with_retry(self, executor, turn, registry):
        """Execute with retry policy applied."""
        if self._retry_policy:
            @with_retry(self._retry_policy)
            def _run():
                return executor.run(turn, registry)
            return _run()
        return executor.run(turn, registry)

    def execute_stream(
        self,
        ticket_id: str,
        action: str,
        payload: dict[str, Any],
        injected_context: str = "",
        context_trace: list[str] | None = None,
    ) -> Generator[dict[str, Any], None, None]:
        """
        Streaming equivalent of execute().
        Yields chunks from LLMDrivenExecutor.run_stream(), and finally yields:
        {"type": "harness_response", "response": HarnessResponse(...)}
        """
        classification = self.classifier.classify(action)
        use_llm = (
            classification.executor_type == "reasoning"
            and self.llm_executor is not None
        )

        # Inject dynamic context if not provided
        if not injected_context and hasattr(self, "context_router") and self.context_router:
            logger.info(f"[{ticket_id}] Building dynamic context route...")
            ctx = self.context_router.resolve(action)
            injected_context = ctx["payload"]
            if not context_trace:
                context_trace = ctx.get("trace", [])

        executor_label = "llm_driven" if use_llm else "rule_based"

        logger.info(
            f"[{ticket_id}] action={action} "
            f"classified={classification.executor_type} "
            f"executor={executor_label} (Stream)"
        )

        turn = TurnContext(
            ticket_id=ticket_id,
            action=action,
            payload=payload,
            injected_context=injected_context,
            context_trace=context_trace or [],
        )

        session = self.session_store.begin(ticket_id, action, executor_label)
        results = []

        try:
            if use_llm:
                stream_gen = self.llm_executor.run_stream(turn, self.registry)
                for chunk in stream_gen:
                    if chunk.get("type") == "final_results":
                        results = chunk.get("results", [])
                    yield chunk
            else:
                results = self.rule_executor.run(turn, self.registry)
                yield {"type": "final_results", "results": results}

        except Exception as e:
            logger.error(f"[{ticket_id}] Stream Executor crashed: {e}", exc_info=True)
            self.session_store.end(session.session_id, "failed")
            yield {"type": "error", "error": str(e)}
            return

        for r in results:
            self.session_store.record_step(
                session_id=session.session_id,
                tool_name=r.tool_name,
                input_payload=payload if r.tool_name == action else {},
                output=r.output,
                status=r.status,
                duration_ms=r.duration_ms,
                error=r.error,
            )

        statuses = [r.status for r in results]
        if all(s == "success" for s in statuses):
            final_status = "success"
        elif any(s in ("success", "partial") for s in statuses):
            final_status = "partial"
        else:
            final_status = "failed"

        self.session_store.end(session.session_id, final_status)

        response = HarnessResponse(
            ticket_id=ticket_id,
            action=action,
            final_status=final_status,
            results=results,
            executor_used=executor_label,
            session_id=session.session_id,
        )

        yield {"type": "harness_response", "response": response}

    # ------------------------------------------------------------------
    #  Introspection
    # ------------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        """Runtime health summary."""
        result: dict[str, Any] = {
            "tools_registered": len(self.registry),
            "tool_names": self.registry.list_tools(),
            "llm_enabled": self.llm_executor is not None,
            "llm_model": self.llm_executor.model if self.llm_executor else None,
        }
        if self.provider_registry:
            result["providers"] = self.provider_registry.list_providers()
        if self.council_mode:
            result["council_mode"] = self.council_mode
            result["expert_group"] = self._current_expert_group
        return result

    # ------------------------------------------------------------------
    #  Expert Council Integration
    # ------------------------------------------------------------------

    def enable_expert_council(
        self,
        expert_group: str = "IEVBP",
        project_dir: str | None = None,
    ) -> None:
        """
        Enable Expert Council orchestration for a specific expert group.

        Args:
            expert_group: Expert group ID (e.g., "IEVBP")
            project_dir: Optional project directory for batch processing
        """
        self._current_expert_group = expert_group

        # Initialize orchestrators
        self._role_switch_orchestrator = RoleSwitchOrchestrator(bot_root=self.bot_root)
        self._e2_batch_orchestrator = E2BatchOrchestrator(
            bot_root=self.bot_root,
            project_dir=project_dir,
        )
        self._e5_supervisor_orchestrator = E5SupervisorOrchestrator(
            bot_root=self.bot_root,
            project_dir=project_dir,
        )

        logger.info(f"Expert Council enabled for {expert_group}")

    def get_stage_mechanism(self, stage_id: str) -> str:
        """
        Get the execution mechanism for a stage.

        Returns:
            "role_switch" or "true_fission"
        """
        return self.STAGE_MECHANISM.get(stage_id, "role_switch")

    def switch_role(
        self,
        role_name: str,
        stage_id: str | None = None,
        additional_context: dict[str, Any] | None = None,
    ) -> str:
        """
        Switch to a sub-expert role (Role-Switch mechanism).

        Used for E1/E3/E4 which operate within the same session.

        Args:
            role_name: Role to switch to (e.g., "E1_strategist")
            stage_id: Optional stage being executed
            additional_context: Optional additional context

        Returns:
            Prompt to inject into LLM context
        """
        if not self._role_switch_orchestrator:
            raise RuntimeError("Expert Council not enabled. Call enable_expert_council() first.")

        if not self._current_expert_group:
            raise RuntimeError("No expert group set. Call enable_expert_council() first.")

        return self._role_switch_orchestrator.switch_to(
            expert_group=self._current_expert_group,
            role_name=role_name,
            stage_id=stage_id,
            additional_context=additional_context,
        )

    def prepare_e2_batch(
        self,
        batch_id: int,
        provinces: list | None = None,
        scope_report_path: str | None = None,
        output_directory: str | None = None,
        procurement_type: str | None = None,
    ) -> dict[str, Any]:
        """
        Prepare E2 Collector batch spawn (True Fission mechanism).

        Returns parameters for Claude Code Agent tool invocation.

        Args:
            batch_id: Batch number (1-6)
            provinces: Optional custom province list
            scope_report_path: Path to scope report
            output_directory: Output directory
            procurement_type: Type of procurement

        Returns:
            Dict with Agent tool parameters
        """
        if not self._e2_batch_orchestrator:
            raise RuntimeError("Expert Council not enabled. Call enable_expert_council() first.")

        return self._e2_batch_orchestrator.create_agent_tool_call(
            batch_id=batch_id,
            scope_report_path=scope_report_path,
            output_directory=output_directory,
            procurement_type=procurement_type,
        )

    def prepare_e5_intervention(
        self,
        mode: str,
        stage_id: str,
        batch_id: int | None = None,
        batch_results: list | None = None,
        deliverables: list | None = None,
    ) -> dict[str, Any]:
        """
        Prepare E5 Supervisor intervention (True Fission mechanism).

        Args:
            mode: "pre_brief", "mid_check", or "post_review"
            stage_id: Stage being supervised
            batch_id: Batch ID (for mid_check)
            batch_results: Batch results (for mid_check)
            deliverables: Deliverables (for post_review)

        Returns:
            Dict with Agent tool parameters
        """
        if not self._e5_supervisor_orchestrator:
            raise RuntimeError("Expert Council not enabled. Call enable_expert_council() first.")

        if mode == "pre_brief":
            return self._e5_supervisor_orchestrator.prepare_prebrief(stage_id=stage_id)
        elif mode == "mid_check":
            return self._e5_supervisor_orchestrator.prepare_midcheck(
                batch_id=batch_id or 1,
                batch_results=batch_results or [],
                stage_id=stage_id,
            )
        elif mode == "post_review":
            return self._e5_supervisor_orchestrator.prepare_postreview(
                stage_id=stage_id,
                deliverables=deliverables or [],
            )
        else:
            raise ValueError(f"Unknown mode: {mode}. Must be pre_brief, mid_check, or post_review")

    def execute_council_stage(
        self,
        ticket_id: str,
        stage_id: str,
        payload: dict[str, Any],
        injected_context: str = "",
    ) -> HarnessResponse:
        """
        Execute a stage using the appropriate Expert Council mechanism.

        Automatically selects Role-Switch or True Fission based on stage.

        Args:
            ticket_id: Ticket identifier
            stage_id: Stage to execute
            payload: Stage payload
            injected_context: Optional injected context

        Returns:
            HarnessResponse
        """
        mechanism = self.get_stage_mechanism(stage_id)

        if mechanism == "role_switch":
            # Role-Switch: Inject role context and execute
            role_name = self._get_role_for_stage(stage_id)
            if role_name and self._role_switch_orchestrator:
                role_prompt = self.switch_role(role_name, stage_id)
                injected_context = f"{injected_context}\n\n{role_prompt}" if injected_context else role_prompt

            return self.execute(
                ticket_id=ticket_id,
                action=stage_id.lower(),
                payload=payload,
                injected_context=injected_context,
            )

        else:
            # True Fission: Return instructions for Agent tool
            # The actual subagent spawn is handled by Claude Code's Agent tool
            logger.info(f"[{ticket_id}] Stage {stage_id} requires True Fission (Agent tool)")

            return HarnessResponse(
                ticket_id=ticket_id,
                action=stage_id.lower(),
                final_status="pending",
                executor_used="true_fission",
                results=[],
                system_message=(
                    f"Stage {stage_id} requires True Fission execution. "
                    f"Use the Agent tool with parameters from prepare_e2_batch() or prepare_e5_intervention()."
                ),
            )

    def _get_role_for_stage(self, stage_id: str) -> str | None:
        """Get the role name for a stage."""
        stage_roles = {
            "S0_REQUIREMENT_DIALOGUE": "E1_strategist",
            "S0_SCOPE_CONFIRMATION": "E1_strategist",
            "S4_DATABASE_CONSTRUCTION": "E3_data_architect",
            "S5_ITS_MODELING": "E4_analyst",
            "S6_VISUALIZATION": "E4_analyst",
            "S7_REPORT": "E4_analyst",
        }
        return stage_roles.get(stage_id)

    def get_council_status(self) -> dict[str, Any]:
        """Get Expert Council status."""
        if not self.council_mode:
            return {"enabled": False}

        status = {
            "enabled": True,
            "council_mode": self.council_mode,
            "expert_group": self._current_expert_group,
        }

        if self._role_switch_orchestrator:
            role = self._role_switch_orchestrator.get_current_context()
            status["current_role"] = role.expert_id if role else None

        if self._e2_batch_orchestrator:
            status["e2_progress"] = self._e2_batch_orchestrator.get_progress()

        if self._e5_supervisor_orchestrator:
            status["e5_interventions"] = self._e5_supervisor_orchestrator.get_intervention_summary()

        return status

    def execute_e2_batch_with_supervision(
        self,
        batch_id: int,
        scope_report_path: str | None = None,
        output_directory: str | None = None,
        procurement_type: str | None = None,
    ) -> dict[str, Any]:
        """
        Execute E2 batch with complete E5 supervision integration.

        This method provides the complete batch execution flow:
        1. Prepare batch spawn parameters
        2. Return Agent tool parameters for batch execution
        3. Include E5 mid-check trigger parameters

        The actual execution is done via Claude Code's Agent tool,
        this method prepares all necessary parameters.

        Args:
            batch_id: Batch number (1-6)
            scope_report_path: Path to scope report
            output_directory: Output directory
            procurement_type: Type of procurement

        Returns:
            Dict with batch spawn params, midcheck trigger params, and E5 intervention params
        """
        if not self._e2_batch_orchestrator:
            raise RuntimeError("Expert Council not enabled. Call enable_expert_council() first.")

        # Prepare batch spawn parameters
        self._e2_batch_orchestrator.prepare_batch_spawn(
            batch_id=batch_id,
            scope_report_path=scope_report_path,
            output_directory=output_directory,
            procurement_type=procurement_type,
        )

        # Prepare E5 pre-brief for the stage (if applicable)
        e5_prebrief_params = None
        if self._e5_supervisor_orchestrator:
            e5_prebrief_params = self._e5_supervisor_orchestrator.prepare_prebrief(
                stage_id="S3_LLM_EXTRACTION"
            )

        return {
            "batch_id": batch_id,
            "batch_spawn_params": self._e2_batch_orchestrator.create_agent_tool_call(
                batch_id=batch_id,
                scope_report_path=scope_report_path,
                output_directory=output_directory,
                procurement_type=procurement_type,
            ),
            "midcheck_trigger_ready": True,
            "e5_prebrief_params": e5_prebrief_params,
            "e5_midcheck_prepare_fn": "prepare_e5_intervention(mode='mid_check', ...)",
            "instructions": (
                f"To execute batch {batch_id}:\n"
                f"1. Call Agent tool with batch_spawn_params\n"
                f"2. After batch completes, call trigger_midcheck() on the batch result\n"
                f"3. If midcheck triggers, call Agent tool with e5_midcheck_params"
            ),
        }
