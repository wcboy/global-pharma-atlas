"""Workspace governance tests for BOT100 agent tooling and memory routing."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

_BOT100_ROOT = Path(__file__).resolve().parents[1]
_BOT100_SRC = _BOT100_ROOT / "src"
if str(_BOT100_SRC) not in sys.path:
    sys.path.insert(0, str(_BOT100_SRC))

from bot100.context_router import ContextRouter  # noqa: E402
from bot100.harness.integration import build_runtime  # noqa: E402
from bot100.harness.tool_catalog import load_tool_catalog  # noqa: E402

REQUIRED_CATALOG_FIELDS = {
    "layer",
    "domain",
    "permission",
    "side_effect",
    "owner",
    "read_write_boundary",
    "memory_context",
    "use_when",
}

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
            yield from component.get("paths", [])


def test_tool_catalog_covers_all_registered_tools_and_permission_metadata() -> None:
    runtime = build_runtime(bot_root=str(_BOT100_ROOT))
    catalog = load_tool_catalog(_BOT100_ROOT)
    tools = catalog["tools"]

    registered = set(runtime.registry.list_tools())
    assert len(registered) == 45
    assert registered.issubset(set(tools))

    for name in sorted(registered):
        entry = tools[name]
        assert REQUIRED_CATALOG_FIELDS.issubset(entry), name
        assert entry["permission"] == runtime.registry.get_permission(name).level
        assert isinstance(entry["memory_context"], list) and entry["memory_context"], name
        assert entry["side_effect"] != "none" or entry["permission"] == "auto"
        if entry["side_effect"] in HIGH_RISK_SIDE_EFFECTS:
            assert entry["permission"] == "approve", name

    schemas = {schema["name"]: schema for schema in runtime.registry.get_all_schemas()}
    assert schemas["bot050_get_scene_graph"]["catalog"]["layer"] == "domain.policy_graph"
    assert schemas["drug_price_merge_country"]["catalog"]["permission"] == "approve"
    assert "[layer=domain.drug_price" in schemas["drug_price_merge_country"]["description"]


def test_context_manifest_and_memory_governance_paths_are_real() -> None:
    manifest_path = _BOT100_ROOT / "config" / "context_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    missing = [
        path
        for path in _manifest_paths(manifest)
        if not (_BOT100_ROOT / path).exists()
    ]
    assert missing == []

    tool_hierarchy = _BOT100_ROOT / "memory" / "3_methods_tools" / "tool_hierarchy.md"
    memory_governance = _BOT100_ROOT / "memory" / "5_preferences" / "memory_governance.md"
    assert tool_hierarchy.exists()
    assert memory_governance.exists()
    assert "drug_price_merge_country" in tool_hierarchy.read_text(encoding="utf-8")
    assert "approve" in tool_hierarchy.read_text(encoding="utf-8")
    assert "不写" in memory_governance.read_text(encoding="utf-8")


def test_context_router_loads_domain_memory_for_new_tool_layers() -> None:
    router = ContextRouter(str(_BOT100_ROOT))

    drug_ctx = router.resolve("drug_price_get_pricing")
    graph_ctx = router.resolve("bot050_get_scene_graph")
    memory_ctx = router.resolve("trigger_kairos_dream")

    assert any("drug_price_ctx" in item for item in drug_ctx["trace"])
    assert "memory/3_methods_tools/drug_price_tools.md" in drug_ctx["payload"]
    assert any("policy_graph_ctx" in item for item in graph_ctx["trace"])
    assert "memory/3_methods_tools/policy_graph_tools.md" in graph_ctx["payload"]
    assert any("memory_governance_ctx" in item for item in memory_ctx["trace"])
    assert "memory/5_preferences/memory_governance.md" in memory_ctx["payload"]


def test_workspace_audit_script_reports_clean_json_state() -> None:
    proc = subprocess.run(
        [sys.executable, "scripts/audit_agent_workspace.py", "--json"],
        cwd=_BOT100_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["ok"] is True
    assert report["registered_tool_count"] == 45
    assert report["missing_catalog_tools"] == []
    assert report["permission_mismatches"] == []
    assert report["missing_context_paths"] == []
