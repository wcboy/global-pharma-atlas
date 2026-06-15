#!/usr/bin/env python3
"""Audit BOT100 agent workspace governance state."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterable


BOT100_ROOT = Path(__file__).resolve().parents[1]
SRC = BOT100_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from bot100.harness.integration import build_runtime  # noqa: E402
from bot100.harness.tool_catalog import load_tool_catalog  # noqa: E402


HIGH_RISK_SIDE_EFFECTS = {
    "external_write",
    "warehouse_write",
    "destructive_write",
}


def _manifest_paths(manifest: dict[str, Any]) -> Iterable[str]:
    for section in manifest.get("layers", {}).values():
        for component in section.get("components", []):
            if "path" in component:
                yield component["path"]
            for path in component.get("paths", []):
                yield path


def run_audit() -> dict[str, Any]:
    runtime = build_runtime(bot_root=str(BOT100_ROOT))
    registered = sorted(runtime.registry.list_tools())
    catalog = load_tool_catalog(BOT100_ROOT)
    catalog_tools = catalog.get("tools", {})

    missing_catalog_tools = [name for name in registered if name not in catalog_tools]
    extra_catalog_tools = [name for name in sorted(catalog_tools) if name not in registered]
    permission_mismatches = []
    high_risk_permission_errors = []
    for name in registered:
        entry = catalog_tools.get(name)
        if not entry:
            continue
        runtime_permission = runtime.registry.get_permission(name).level
        if entry.get("permission") != runtime_permission:
            permission_mismatches.append(
                {
                    "tool": name,
                    "catalog": entry.get("permission"),
                    "runtime": runtime_permission,
                }
            )
        if entry.get("side_effect") in HIGH_RISK_SIDE_EFFECTS and runtime_permission != "approve":
            high_risk_permission_errors.append(
                {
                    "tool": name,
                    "side_effect": entry.get("side_effect"),
                    "runtime": runtime_permission,
                }
            )

    manifest_path = BOT100_ROOT / "config" / "context_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    missing_context_paths = [
        path
        for path in _manifest_paths(manifest)
        if not (BOT100_ROOT / path).exists()
    ]

    required_memory_paths = [
        "memory/INDEX.md",
        "memory/3_methods_tools/INDEX.md",
        "memory/3_methods_tools/tool_hierarchy.md",
        "memory/5_preferences/INDEX.md",
        "memory/5_preferences/memory_governance.md",
    ]
    missing_memory_paths = [
        path for path in required_memory_paths if not (BOT100_ROOT / path).exists()
    ]

    ok = not any(
        [
            missing_catalog_tools,
            permission_mismatches,
            high_risk_permission_errors,
            missing_context_paths,
            missing_memory_paths,
        ]
    )
    return {
        "ok": ok,
        "registered_tool_count": len(registered),
        "catalog_tool_count": len(catalog_tools),
        "missing_catalog_tools": missing_catalog_tools,
        "extra_catalog_tools": extra_catalog_tools,
        "permission_mismatches": permission_mismatches,
        "high_risk_permission_errors": high_risk_permission_errors,
        "missing_context_paths": missing_context_paths,
        "missing_memory_paths": missing_memory_paths,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit BOT100 agent workspace governance.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON.")
    args = parser.parse_args()

    report = run_audit()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "OK" if report["ok"] else "FAILED"
        print(f"BOT100 agent workspace audit: {status}")
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
