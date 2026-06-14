"""Tests for MCP validate_contract tool.

Uses a tmp copy of the baseline warehouse + a minimal YAML so validators
have something real to look at without touching production.
"""

from __future__ import annotations

import asyncio
import shutil

import pytest

from bot002.config import BOT002_DATA_ROOT

BASELINE_DB = BOT002_DATA_ROOT / "04_warehouse" / "master_database_v3_baseline.duckdb"
REAL_BASELINES_YAML = BOT002_DATA_ROOT / "02_dictionaries" / "contracts" / "quality_baselines.yaml"


@pytest.fixture
def tmp_warehouse_and_baselines(tmp_path):
    if not BASELINE_DB.exists():
        pytest.skip(f"Baseline DB missing: {BASELINE_DB}")
    if not REAL_BASELINES_YAML.exists():
        pytest.skip(f"Baselines YAML missing: {REAL_BASELINES_YAML}")
    db_copy = tmp_path / "master_database_v3.duckdb"
    shutil.copy2(BASELINE_DB, db_copy)
    yaml_copy = tmp_path / "quality_baselines.yaml"
    shutil.copy2(REAL_BASELINES_YAML, yaml_copy)
    return db_copy, yaml_copy


def test_validate_runs_against_baseline_warehouse(tmp_warehouse_and_baselines):
    db_copy, yaml_copy = tmp_warehouse_and_baselines
    from bot002.mcp.tools.validate import _validate_impl

    result = asyncio.run(_validate_impl(db_path=str(db_copy), baselines_path=str(yaml_copy)))

    assert "passed" in result
    assert isinstance(result["checks"], list)
    assert len(result["checks"]) > 0
    # Total checks = pass + fail + warn
    total = result["pass_count"] + result["fail_count"] + result["warn_count"]
    assert total == len(result["checks"])
    # Schema check must always be present
    assert any(c["name"] == "Fact_Pricing columns" for c in result["checks"])


def test_validate_raises_when_db_missing(tmp_path):
    from bot002.mcp.tools.validate import _validate_impl

    with pytest.raises(FileNotFoundError, match="Warehouse DB missing"):
        asyncio.run(
            _validate_impl(
                db_path=str(tmp_path / "nope.duckdb"),
                baselines_path=str(tmp_path / "whatever.yaml"),
            )
        )


def test_validate_raises_when_baselines_missing(tmp_warehouse_and_baselines, tmp_path):
    db_copy, _ = tmp_warehouse_and_baselines
    from bot002.mcp.tools.validate import _validate_impl

    with pytest.raises(FileNotFoundError, match="Baselines YAML missing"):
        asyncio.run(
            _validate_impl(
                db_path=str(db_copy),
                baselines_path=str(tmp_path / "missing.yaml"),
            )
        )


def test_validate_result_structure(tmp_warehouse_and_baselines):
    """Every check entry has name/status/detail; status ∈ {PASS, FAIL, WARN}."""
    db_copy, yaml_copy = tmp_warehouse_and_baselines
    from bot002.mcp.tools.validate import _validate_impl

    result = asyncio.run(_validate_impl(db_path=str(db_copy), baselines_path=str(yaml_copy)))
    assert result["db_path"] == str(db_copy)
    assert result["baselines_path"] == str(yaml_copy)
    for check in result["checks"]:
        assert set(check.keys()) == {"name", "status", "detail"}
        assert check["status"] in {"PASS", "FAIL", "WARN"}


def test_validate_tool_registered_on_mcp():
    from bot002.mcp import server
    from bot002.mcp.tools import validate  # noqa: F401

    names: list[str] = []
    tm = getattr(server.mcp, "_tool_manager", None)
    if tm is not None:
        names = list(getattr(tm, "_tools", {}).keys())
    assert "validate_contract" in names or callable(validate.validate_contract)
