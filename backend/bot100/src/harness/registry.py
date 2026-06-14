"""
BOT100 Harness — ToolRegistry

Single source of truth for tool discovery, lookup, and permission gating.
Executors query the registry; they never hold direct tool references.
"""
from __future__ import annotations

import logging

from .models import ToolPermission
from .tool_catalog import augment_tool_description, get_tool_catalog_entry
from .tools import BaseTool

logger = logging.getLogger("BOT100_Registry")


class ToolRegistry:
    """
    Registers BaseTool instances and provides discovery + permission gating.

    Usage:
        registry = ToolRegistry()
        registry.register(ScrapePolicyTool(), permission=ToolPermission("notify"))
        tool = registry.get("scrape_policy")
        tool.execute(payload)
    """

    def __init__(self):
        self._tools: dict[str, BaseTool] = {}
        self._permissions: dict[str, ToolPermission] = {}

    def register(self, tool: BaseTool, permission: ToolPermission | None = None) -> None:
        """Register a tool. Overwrites if name already exists (with warning)."""
        if tool.name in self._tools:
            logger.warning(f"Overwriting existing tool: {tool.name}")
        self._tools[tool.name] = tool
        self._permissions[tool.name] = permission or ToolPermission()
        logger.debug(f"Registered tool: {tool.name} [permission={self._permissions[tool.name].level}]")

    def get(self, name: str) -> BaseTool | None:
        """Lookup a tool by exact name."""
        return self._tools.get(name)

    def get_permission(self, name: str) -> ToolPermission:
        """Return permission metadata for a tool."""
        return self._permissions.get(name, ToolPermission())

    def has(self, name: str) -> bool:
        return name in self._tools

    def list_tools(self) -> list[str]:
        """Return all registered tool names."""
        return list(self._tools.keys())

    def list_tools_by_permission(self, level: str) -> list[str]:
        """Return tool names filtered by permission level."""
        return [
            name for name, perm in self._permissions.items()
            if perm.level == level
        ]

    def get_schema(self, name: str) -> dict | None:
        """Return a tool's input_schema for validation or LLM prompt injection."""
        tool = self._tools.get(name)
        if tool is None:
            return None
        catalog_entry = get_tool_catalog_entry(name)
        return {
            "name": tool.name,
            "description": augment_tool_description(tool.description, catalog_entry),
            "input_schema": getattr(tool, "input_schema", {}),
            "catalog": catalog_entry or {},
        }

    def get_all_schemas(self) -> list[dict]:
        """
        Return all tool schemas in a format suitable for LLM tool_use injection.
        Each entry: {"name": ..., "description": ..., "input_schema": ..., "catalog": ...}
        """
        schemas = []
        for name, tool in self._tools.items():
            catalog_entry = get_tool_catalog_entry(name)
            schemas.append({
                "name": tool.name,
                "description": augment_tool_description(tool.description, catalog_entry),
                "input_schema": getattr(tool, "input_schema", {}),
                "catalog": catalog_entry or {},
            })
        return schemas

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools
