"""Machine-readable BOT100 tool hierarchy catalog."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

REQUIRED_TOOL_CATALOG_FIELDS = {
    "layer",
    "domain",
    "permission",
    "side_effect",
    "owner",
    "read_write_boundary",
    "memory_context",
    "use_when",
}


def _default_bot_root() -> Path:
    return Path(__file__).resolve().parents[2]


@lru_cache(maxsize=4)
def _load_tool_catalog_cached(bot_root: str) -> dict[str, Any]:
    path = Path(bot_root) / "config" / "tool_catalog.json"
    with open(path, encoding="utf-8") as f:
        catalog = json.load(f)
    _validate_tool_catalog(catalog, path)
    return catalog


def load_tool_catalog(bot_root: str | Path | None = None) -> dict[str, Any]:
    """Load and validate the BOT100 tool catalog."""
    root = Path(bot_root) if bot_root is not None else _default_bot_root()
    return _load_tool_catalog_cached(str(root.resolve()))


def get_tool_catalog_entry(
    tool_name: str,
    *,
    bot_root: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return one catalog entry, or None when a legacy/unmanaged tool is absent."""
    return load_tool_catalog(bot_root).get("tools", {}).get(tool_name)


def augment_tool_description(description: str, catalog_entry: dict[str, Any] | None) -> str:
    """Append compact hierarchy metadata to a tool description for LLM routing."""
    if not catalog_entry:
        return description
    layer = catalog_entry.get("layer", "unknown")
    domain = catalog_entry.get("domain", "unknown")
    permission = catalog_entry.get("permission", "auto")
    side_effect = catalog_entry.get("side_effect", "unknown")
    return (
        f"{description} "
        f"[layer={layer}; domain={domain}; permission={permission}; side_effect={side_effect}]"
    )


def _validate_tool_catalog(catalog: dict[str, Any], path: Path) -> None:
    tools = catalog.get("tools")
    if not isinstance(tools, dict):
        raise ValueError(f"{path} must contain object field: tools")
    for name, entry in tools.items():
        if not isinstance(entry, dict):
            raise ValueError(f"{path}: tools.{name} must be an object")
        missing = REQUIRED_TOOL_CATALOG_FIELDS - set(entry)
        if missing:
            raise ValueError(f"{path}: tools.{name} missing fields: {sorted(missing)}")
        if entry["permission"] not in {"auto", "notify", "approve"}:
            raise ValueError(f"{path}: tools.{name}.permission is invalid")
        if not isinstance(entry["memory_context"], list) or not entry["memory_context"]:
            raise ValueError(f"{path}: tools.{name}.memory_context must be a non-empty list")
