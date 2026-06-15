"""
BOT100 Agent Harness — Dual-Executor Architecture

Public API:
    from bot100.harness import HarnessRuntime, BaseTool, ToolPermission
    from bot100.harness.llm_provider import LLMProviderRegistry, LLMProvider
    from bot100.harness.registry import ToolRegistry
    from bot100.harness.session_store import SessionStore
    from bot100.harness.tools import ToolConfig, ScrapePolicyTool, ...

Expert Council Orchestration:
    from bot100.harness.role_switch_orchestrator import RoleSwitchOrchestrator
    from bot100.harness.e2_batch_orchestrator import E2BatchOrchestrator
    from bot100.harness.e5_supervisor_orchestrator import E5SupervisorOrchestrator
    from bot100.harness.standalone_subagent_simulator import StandaloneSubagentSimulator
"""
from .e2_batch_orchestrator import BatchConfig, BatchResult, E2BatchOrchestrator
from .e5_supervisor_orchestrator import (
    E5Context,
    E5Result,
    E5SupervisorOrchestrator,
    InterventionMode,
    Verdict,
)
from .llm_provider import LLMProvider, LLMProviderRegistry
from .models import (
    ActionClassification,
    HarnessResponse,
    SessionRecord,
    SessionStep,
    ToolExecutionResult,
    ToolPermission,
    TurnContext,
)
from .registry import ToolRegistry

# Expert Council Orchestration
from .role_switch_orchestrator import RoleContext, RoleSwitchOrchestrator
from .runtime import HarnessRuntime
from .session_store import SessionStore
from .standalone_subagent_simulator import (
    LLMBackend,
    StandaloneSubagentSimulator,
    SubagentResult,
    SubagentTask,
)
from .tools import BaseTool, ToolConfig

__all__ = [
    # Core Harness
    "HarnessRuntime",
    "BaseTool",
    "ToolConfig",
    "ToolRegistry",
    "SessionStore",
    "ToolPermission",
    "ToolExecutionResult",
    "HarnessResponse",
    "TurnContext",
    "ActionClassification",
    "SessionRecord",
    "SessionStep",
    "LLMProvider",
    "LLMProviderRegistry",
    # Expert Council Orchestration
    "RoleSwitchOrchestrator",
    "RoleContext",
    "E2BatchOrchestrator",
    "BatchConfig",
    "BatchResult",
    "E5SupervisorOrchestrator",
    "InterventionMode",
    "Verdict",
    "E5Context",
    "E5Result",
    "StandaloneSubagentSimulator",
    "SubagentTask",
    "SubagentResult",
    "LLMBackend",
]
