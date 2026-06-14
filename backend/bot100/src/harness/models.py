"""
BOT100 Harness — Core Data Models

All dataclasses used across registry, executors, runtime, and session_store.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
#  Tool Execution
# ---------------------------------------------------------------------------

@dataclass
class ToolExecutionResult:
    """Output of a single tool invocation."""
    tool_name: str
    status: str  # "success", "failed", "partial", "skipped"
    output: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    duration_ms: int = 0


# ---------------------------------------------------------------------------
#  Turn / Request Context
# ---------------------------------------------------------------------------

@dataclass
class TurnContext:
    """Local state for a single ticket execution turn."""
    ticket_id: str
    action: str
    payload: dict[str, Any]
    injected_context: str = ""
    context_trace: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
#  Harness Response
# ---------------------------------------------------------------------------

@dataclass
class HarnessResponse:
    """Final result after the runtime processes a ticket."""
    ticket_id: str
    action: str
    final_status: str  # "success", "failed", "partial", "blocked"
    results: list[ToolExecutionResult] = field(default_factory=list)
    executor_used: str = ""  # "rule_based" or "llm_driven"
    session_id: str = ""
    system_error: str | None = None


# ---------------------------------------------------------------------------
#  Permission & Classification
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ToolPermission:
    """Permission metadata for a registered tool."""
    level: str = "auto"  # "auto", "notify", "approve"


@dataclass(frozen=True)
class ActionClassification:
    """How an action should be executed."""
    action: str
    executor_type: str  # "deterministic" or "reasoning"
    tool_name: str  # primary tool to invoke for rule-based execution


# ---------------------------------------------------------------------------
#  Session Trace
# ---------------------------------------------------------------------------

@dataclass
class SessionStep:
    """A single step in an execution trace."""
    tool_name: str
    input_payload: dict[str, Any]
    output: dict[str, Any]
    status: str
    duration_ms: int = 0
    error: str | None = None


@dataclass
class SessionRecord:
    """Complete execution trace for one ticket."""
    session_id: str
    ticket_id: str
    action: str
    executor_used: str
    steps: list[SessionStep] = field(default_factory=list)
    final_status: str = "pending"
    started_at: str = ""
    ended_at: str = ""
