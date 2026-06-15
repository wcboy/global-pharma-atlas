#!/usr/bin/env python3
"""
BOT100 Harness — ProSpec Circuit Breaker Manager
=================================================

Unified circuit breaker management for ProSpec pipeline execution.

Integrates:
- Stage-level retry tracking (from pipeline.json max_retries)
- E5 Supervisor escalation decisions
- Omni-channel alerting (Telegram/飞书)
- harness.json state management

Usage:
    from bot100.harness.resilience.prospec_circuit_breaker import ProSpecCircuitBreaker

    breaker = ProSpecCircuitBreaker(expert_id="IEVBP", project_dir="/path/to/project")

    # Check if stage can proceed
    if breaker.can_proceed("S3_LLM_EXTRACTION"):
        # Execute stage...
        if stage_failed:
            breaker.record_failure("S3_LLM_EXTRACTION", reason="E5 post-review FAIL")
    else:
        # Stage is blocked, needs human intervention
        breaker.escalate("S3_LLM_EXTRACTION")
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

logger = logging.getLogger("BOT100_ProSpecCB")


class ProSpecCircuitState(StrEnum):
    """ProSpec circuit breaker states."""
    HEALTHY = "healthy"              # Normal operation
    DEGRADED = "degraded"            # Some failures, still operational
    BLOCKED = "blocked_needs_human"  # Requires human intervention
    RECOVERING = "recovering"        # Attempting recovery


@dataclass
class StageRetryState:
    """Retry state for a single stage."""
    stage_id: str
    max_retries: int = 3
    retry_count: int = 0
    last_failure_reason: str = ""
    last_failure_time: str = ""
    last_success_time: str = ""
    state: ProSpecCircuitState = ProSpecCircuitState.HEALTHY


@dataclass
class CircuitBreakerEvent:
    """Event record for circuit breaker actions."""
    timestamp: str
    stage_id: str
    event_type: str  # "failure", "success", "escalation", "recovery"
    reason: str
    state_before: str
    state_after: str


class ProSpecCircuitBreaker:
    """
    ProSpec-specific circuit breaker for IEVBP pipeline management.

    This class provides:
    1. Stage-level retry tracking
    2. Automatic escalation to blocked state
    3. Omni-channel alerting integration
    4. harness.json state synchronization

    The circuit breaker follows these rules:
    - Each stage has max_retries (from pipeline.json)
    - After max_retries failures, stage → blocked_needs_human
    - Escalation sends alert via omni_channel
    - Human intervention required to reset
    """

    def __init__(
        self,
        expert_id: str,
        project_dir: str,
        pipeline_path: str | None = None,
        harness_path: str | None = None,
        escalation_channels: list[str] | None = None,
    ):
        """
        Initialize ProSpec circuit breaker.

        Args:
            expert_id: Expert identifier (e.g., "IEVBP")
            project_dir: Path to project directory
            pipeline_path: Override path to pipeline.json
            harness_path: Override path to harness.json
            escalation_channels: Channels for escalation (default: ["telegram", "feishu"])
        """
        self.expert_id = expert_id
        self.project_dir = Path(project_dir)
        self.escalation_channels = escalation_channels or ["telegram", "feishu"]

        # Default paths
        self.pipeline_path = Path(pipeline_path) if pipeline_path else (
            self.project_dir / ".agents" / "skills" / "prospec" / "experts" / expert_id / "pipeline.json"
        )
        self.harness_path = Path(harness_path) if harness_path else (
            self.project_dir / "harness.json"
        )

        # State
        self.stage_states: dict[str, StageRetryState] = {}
        self.event_log: list[CircuitBreakerEvent] = []

        # Load initial state
        self._load_pipeline_config()
        self._load_harness_state()

        logger.info(
            f"[ProSpecCB] Initialized for {expert_id}, "
            f"{len(self.stage_states)} stages tracked"
        )

    def _load_pipeline_config(self) -> None:
        """Load stage retry configurations from pipeline.json."""
        if not self.pipeline_path.exists():
            logger.warning(f"pipeline.json not found: {self.pipeline_path}")
            return

        try:
            pipeline = json.loads(self.pipeline_path.read_text(encoding="utf-8"))
            for stage in pipeline.get("stages", []):
                stage_id = stage.get("id", "")
                max_retries = stage.get("max_retries", 3)

                self.stage_states[stage_id] = StageRetryState(
                    stage_id=stage_id,
                    max_retries=max_retries,
                )

        except Exception as e:
            logger.error(f"Failed to load pipeline config: {e}")

    def _load_harness_state(self) -> None:
        """Load current state from harness.json."""
        if not self.harness_path.exists():
            logger.debug(f"harness.json not found: {self.harness_path}")
            return

        try:
            harness = json.loads(self.harness_path.read_text(encoding="utf-8"))

            # Status mapping from ProSpec standard values to CircuitState
            STATUS_TO_CIRCUIT_STATE = {
                "pending": ProSpecCircuitState.HEALTHY,
                "in_progress": ProSpecCircuitState.HEALTHY,
                "review": ProSpecCircuitState.DEGRADED,
                "done": ProSpecCircuitState.HEALTHY,
                "completed": ProSpecCircuitState.HEALTHY,
                "failed": ProSpecCircuitState.DEGRADED,
                "blocked_needs_human": ProSpecCircuitState.BLOCKED,
                "healthy": ProSpecCircuitState.HEALTHY,
                "degraded": ProSpecCircuitState.DEGRADED,
                "recovering": ProSpecCircuitState.RECOVERING,
            }

            # Handle both list and dict formats for stages
            stages = harness.get("stages", {})
            if isinstance(stages, list):
                # Convert list format to dict: [{"id": "S1", "status": "pending"}] -> {"S1": {...}}
                stages_dict = {s.get("id"): s for s in stages if s.get("id")}
            else:
                stages_dict = stages

            # Update stage states from harness
            for stage_id, stage_data in stages_dict.items():
                if stage_id in self.stage_states:
                    self.stage_states[stage_id].retry_count = stage_data.get("retry_count", 0)

                    # Map status string to CircuitState enum
                    status = stage_data.get("status", "healthy")
                    circuit_state = STATUS_TO_CIRCUIT_STATE.get(
                        status, ProSpecCircuitState.HEALTHY
                    )
                    self.stage_states[stage_id].state = circuit_state

        except Exception as e:
            logger.error(f"Failed to load harness state: {e}")

    def _save_harness_state(self) -> None:
        """Save current state to harness.json."""
        harness = {}

        # Load existing harness if present
        if self.harness_path.exists():
            try:
                harness = json.loads(self.harness_path.read_text(encoding="utf-8"))
            except Exception:
                pass

        # Update stages
        if "stages" not in harness:
            harness["stages"] = {}

        for stage_id, state in self.stage_states.items():
            if stage_id not in harness["stages"]:
                harness["stages"][stage_id] = {}

            harness["stages"][stage_id]["retry_count"] = state.retry_count
            harness["stages"][stage_id]["status"] = state.state.value
            harness["stages"][stage_id]["last_failure_reason"] = state.last_failure_reason

        # Update metadata
        harness["last_updated"] = datetime.now(UTC).isoformat()
        harness["expert_id"] = self.expert_id

        # Write
        self.harness_path.write_text(
            json.dumps(harness, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

    def can_proceed(self, stage_id: str) -> bool:
        """
        Check if a stage can proceed.

        Args:
            stage_id: Stage identifier

        Returns:
            True if stage can proceed, False if blocked
        """
        if stage_id not in self.stage_states:
            # Unknown stage, allow by default
            return True

        state = self.stage_states[stage_id]
        return state.state != ProSpecCircuitState.BLOCKED

    def record_failure(
        self,
        stage_id: str,
        reason: str,
        eval_summary: str | None = None,
    ) -> ProSpecCircuitState:
        """
        Record a stage failure and potentially trigger escalation.

        Args:
            stage_id: Stage identifier
            reason: Failure reason
            eval_summary: Optional E5 evaluation summary

        Returns:
            New circuit breaker state
        """
        if stage_id not in self.stage_states:
            logger.warning(f"Unknown stage: {stage_id}")
            return ProSpecCircuitState.HEALTHY

        state = self.stage_states[stage_id]
        old_state = state.state

        # Update retry count
        state.retry_count += 1
        state.last_failure_reason = reason
        state.last_failure_time = datetime.now(UTC).isoformat()

        # Determine new state
        if state.retry_count >= state.max_retries:
            new_state = ProSpecCircuitState.BLOCKED
            state.state = new_state

            # Log event
            self._log_event(
                stage_id=stage_id,
                event_type="escalation",
                reason=f"Max retries ({state.max_retries}) exceeded: {reason}",
                state_before=old_state.value,
                state_after=new_state.value,
            )

            # Trigger escalation
            self._trigger_escalation(stage_id, reason, eval_summary)
        else:
            new_state = ProSpecCircuitState.DEGRADED
            state.state = new_state

            # Log event
            self._log_event(
                stage_id=stage_id,
                event_type="failure",
                reason=reason,
                state_before=old_state.value,
                state_after=new_state.value,
            )

        # Save state
        self._save_harness_state()

        logger.info(
            f"[ProSpecCB] Stage {stage_id} failure #{state.retry_count}: "
            f"{old_state.value} → {new_state.value}"
        )

        return new_state

    def record_success(self, stage_id: str) -> None:
        """
        Record a stage success, resetting retry count.

        Args:
            stage_id: Stage identifier
        """
        if stage_id not in self.stage_states:
            return

        state = self.stage_states[stage_id]
        old_state = state.state

        # Reset
        state.retry_count = 0
        state.last_failure_reason = ""
        state.last_success_time = datetime.now(UTC).isoformat()
        state.state = ProSpecCircuitState.HEALTHY

        # Log event
        self._log_event(
            stage_id=stage_id,
            event_type="success",
            reason="Stage completed successfully",
            state_before=old_state.value,
            state_after=ProSpecCircuitState.HEALTHY.value,
        )

        # Save state
        self._save_harness_state()

        logger.info(f"[ProSpecCB] Stage {stage_id} success: state → healthy")

    def force_block(self, stage_id: str, reason: str) -> None:
        """
        Force block a stage (e.g., from E5 CRITICAL finding).

        Args:
            stage_id: Stage identifier
            reason: Reason for blocking
        """
        if stage_id not in self.stage_states:
            self.stage_states[stage_id] = StageRetryState(stage_id=stage_id)

        state = self.stage_states[stage_id]
        old_state = state.state

        state.state = ProSpecCircuitState.BLOCKED
        state.last_failure_reason = reason
        state.last_failure_time = datetime.now(UTC).isoformat()

        # Log event
        self._log_event(
            stage_id=stage_id,
            event_type="escalation",
            reason=f"Forced block: {reason}",
            state_before=old_state.value,
            state_after=ProSpecCircuitState.BLOCKED.value,
        )

        # Trigger escalation
        self._trigger_escalation(stage_id, reason)

        # Save state
        self._save_harness_state()

        logger.warning(f"[ProSpecCB] Stage {stage_id} FORCE BLOCKED: {reason}")

    def reset(self, stage_id: str) -> None:
        """
        Reset a blocked stage (human intervention).

        Args:
            stage_id: Stage identifier
        """
        if stage_id not in self.stage_states:
            return

        state = self.stage_states[stage_id]
        old_state = state.state

        # Reset
        state.retry_count = 0
        state.last_failure_reason = ""
        state.state = ProSpecCircuitState.HEALTHY

        # Log event
        self._log_event(
            stage_id=stage_id,
            event_type="recovery",
            reason="Manual reset",
            state_before=old_state.value,
            state_after=ProSpecCircuitState.HEALTHY.value,
        )

        # Save state
        self._save_harness_state()

        logger.info(f"[ProSpecCB] Stage {stage_id} reset to healthy")

    def get_stage_state(self, stage_id: str) -> StageRetryState | None:
        """Get the current state for a stage."""
        return self.stage_states.get(stage_id)

    def get_all_states(self) -> dict[str, StageRetryState]:
        """Get all stage states."""
        return self.stage_states.copy()

    def get_blocked_stages(self) -> list[str]:
        """Get list of blocked stages."""
        return [
            stage_id for stage_id, state in self.stage_states.items()
            if state.state == ProSpecCircuitState.BLOCKED
        ]

    def _log_event(
        self,
        stage_id: str,
        event_type: str,
        reason: str,
        state_before: str,
        state_after: str,
    ) -> None:
        """Log a circuit breaker event."""
        event = CircuitBreakerEvent(
            timestamp=datetime.now(UTC).isoformat(),
            stage_id=stage_id,
            event_type=event_type,
            reason=reason,
            state_before=state_before,
            state_after=state_after,
        )
        self.event_log.append(event)

    def _trigger_escalation(
        self,
        stage_id: str,
        reason: str,
        eval_summary: str | None = None,
    ) -> None:
        """
        Trigger escalation via omni_channel.

        Args:
            stage_id: Stage identifier
            reason: Failure reason
            eval_summary: Optional E5 evaluation summary
        """
        state = self.stage_states.get(stage_id)

        # Build escalation message
        message = (
            f"🚨 **ProSpec Circuit Breaker Alert**\n\n"
            f"**Expert**: {self.expert_id}\n"
            f"**Stage**: {stage_id}\n"
            f"**Status**: 🔴 BLOCKED\n\n"
            f"**Reason**: {reason}\n\n"
        )

        if state:
            message += f"**Retry Count**: {state.retry_count}/{state.max_retries}\n"

        if eval_summary:
            message += f"\n**E5 Summary**: {eval_summary}\n"

        message += (
            f"\n**Action Required**: Human intervention needed.\n"
            f"Run `multica issue status {stage_id} in_progress` after fix."
        )

        # Send via omni_channel
        self._send_escalation(message)

    def _send_escalation(self, message: str) -> None:
        """
        Send escalation message via configured channels (Telegram/Feishu).

        Uses OmniNotifier from src/connectors.py for real message delivery.
        Falls back to logging if connectors are not available.
        """
        # Log the escalation first (always happens)
        logger.warning(f"[ProSpecCB] ESCALATION: {message[:200]}...")
        logger.info(f"[ProSpecCB] Target channels: {self.escalation_channels}")

        try:
            # Import the unified notifier from connectors
            import sys
            connectors_path = self.project_dir / "src"
            if connectors_path.exists():
                sys.path.insert(0, str(connectors_path))

            from bot100.connectors import OmniNotifier

            # Create notifier and send
            notifier = OmniNotifier()
            results = notifier.escalate(message, severity="critical")

            # Log results
            success_channels = [ch for ch, ok in results.items() if ok]
            failed_channels = [ch for ch, ok in results.items() if not ok]

            if success_channels:
                logger.info(f"[ProSpecCB] ✅ Escalation sent to: {', '.join(success_channels)}")
            if failed_channels:
                logger.warning(f"[ProSpecCB] ⚠️ Failed channels: {', '.join(failed_channels)}")

            # Also write to a local escalation log for audit
            self._write_escalation_log(message, results)

        except ImportError as e:
            logger.warning(f"[ProSpecCB] OmniNotifier not available: {e}")
            logger.warning("[ProSpecCB] Falling back to log-only escalation")
            # Still write to local log
            self._write_escalation_log(message, {"log": True})
        except Exception as e:
            logger.error(f"[ProSpecCB] Failed to send escalation: {e}")
            self._write_escalation_log(message, {"error": str(e)})

    def _write_escalation_log(self, message: str, results: dict[str, Any]) -> None:
        """Write escalation to local log file for audit trail."""
        log_dir = self.project_dir / "logs" / "escalations"
        log_dir.mkdir(parents=True, exist_ok=True)

        log_file = log_dir / f"escalation_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.json"
        log_entry = {
            "timestamp": datetime.now(UTC).isoformat(),
            "expert_id": self.expert_id,
            "message": message[:500],  # Truncate for storage
            "channels": self.escalation_channels,
            "results": results,
        }

        try:
            log_file.write_text(json.dumps(log_entry, indent=2, ensure_ascii=False), encoding="utf-8")
            logger.info(f"[ProSpecCB] Escalation log written: {log_file}")
        except Exception as e:
            logger.error(f"[ProSpecCB] Failed to write escalation log: {e}")

    def generate_status_report(self) -> str:
        """Generate a status report for all stages."""
        lines = [
            f"# ProSpec Circuit Breaker Status — {self.expert_id}",
            "",
            f"> Generated: {datetime.now(UTC).isoformat()}",
            "",
            "## Stage Status",
            "",
            "| Stage | State | Retries | Max | Last Failure |",
            "|-------|-------|---------|-----|--------------|",
        ]

        for stage_id, state in self.stage_states.items():
            icon = {
                ProSpecCircuitState.HEALTHY: "🟢",
                ProSpecCircuitState.DEGRADED: "🟡",
                ProSpecCircuitState.BLOCKED: "🔴",
                ProSpecCircuitState.RECOVERING: "🔵",
            }.get(state.state, "❓")

            lines.append(
                f"| {stage_id} | {icon} {state.state.value} | "
                f"{state.retry_count} | {state.max_retries} | "
                f"{state.last_failure_reason[:30] or '-'} |"
            )

        lines.extend([
            "",
            "## Event Log (last 10)",
            "",
        ])

        for event in self.event_log[-10:]:
            lines.append(
                f"- `{event.timestamp}` [{event.event_type}] "
                f"{event.stage_id}: {event.reason[:50]}"
            )

        return "\n".join(lines)


# Convenience function for quick access
def create_prospec_circuit_breaker(
    expert_id: str = "IEVBP",
    project_dir: str | None = None,
) -> ProSpecCircuitBreaker:
    """
    Create a ProSpec circuit breaker instance.

    Args:
        expert_id: Expert identifier
        project_dir: Project directory (defaults to BOT100 root)

    Returns:
        ProSpecCircuitBreaker instance
    """
    if project_dir is None:
        # Try to find BOT100 root
        import os
        project_dir = os.environ.get("BOT100_ROOT", ".")

    return ProSpecCircuitBreaker(
        expert_id=expert_id,
        project_dir=project_dir,
    )
