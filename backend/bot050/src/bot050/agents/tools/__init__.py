"""Tool registry — catalog of verbs the agent can take on a graph."""

from bot050.agents.tools.attachments import REGISTERED_ATTACHMENT_TOOLS
from bot050.agents.tools.memory import REGISTERED_MEMORY_TOOLS
from bot050.agents.tools.read import REGISTERED_READ_TOOLS
from bot050.agents.tools.registry import ToolContext, ToolDefinition, tool_registry
from bot050.agents.tools.write import REGISTERED_WRITE_TOOLS

__all__ = [
    "REGISTERED_ATTACHMENT_TOOLS",
    "REGISTERED_MEMORY_TOOLS",
    "REGISTERED_READ_TOOLS",
    "REGISTERED_WRITE_TOOLS",
    "ToolContext",
    "ToolDefinition",
    "tool_registry",
]
