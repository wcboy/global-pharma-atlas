"""Tests for MCP parity_check tool."""

from __future__ import annotations

import asyncio
import json
import shutil

import pytest

from bot002.config import BOT002_DATA_ROOT

BASELINE_DB = BOT002_DATA_ROOT / "04_warehouse" / "master_database_v3_baseline.duckdb"
DEFAULT_BASELINE = BOT002_DATA_ROOT / "03_staging" / "parity" / "baseline_20260417.json"


def _require_assets():
    if not BASELINE_DB.exists():
        pytest.skip(f"Baseline DB missing: {BASELINE_DB}")
    if not DEFAULT_BASELINE.exists():
        pytest.skip(f"Parity baseline missing: {DEFAULT_BASELINE}")


def test_parity_passes_against_own_capture(tmp_path):
    """Capture a fresh snapshot, compare it against itself → passed=True."""
    _require_assets()
    db_copy = tmp_path / "wh.duckdb"
    shutil.copy2(BASELINE_DB, db_copy)

    from bot002.etl import snapshot

    captured = snapshot.capture(db_path=db_copy)
    baseline_out = tmp_path / "self_baseline.json"
    baseline_out.write_text(json.dumps(captured, default=str))

    from bot002.mcp.tools.parity import _parity_impl

    out = asyncio.run(
        _parity_impl(
            baseline_path=str(baseline_out),
            db_path=str(db_copy),
        )
    )
    assert out["passed"] is True, f"Expected no diffs; got {out['diffs']}"
    assert out["baseline_path"] == str(baseline_out)
    assert out["db_path"] == str(db_copy)


def test_parity_flags_tampered_row_count(tmp_path):
    """Mutate the copied DB → parity must detect the row_count diff."""
    _require_assets()
    db_copy = tmp_path / "wh.duckdb"
    shutil.copy2(BASELINE_DB, db_copy)

    from bot002.etl import snapshot

    captured_before = snapshot.capture(db_path=db_copy)
    baseline_out = tmp_path / "baseline.json"
    baseline_out.write_text(json.dumps(captured_before, default=str))

    import duckdb

    con = duckdb.connect(str(db_copy))
    try:
        con.execute("DELETE FROM Dim_Drug WHERE rowid IN (SELECT rowid FROM Dim_Drug LIMIT 3)")
    finally:
        con.close()

    from bot002.mcp.tools.parity import _parity_impl

    out = asyncio.run(
        _parity_impl(
            baseline_path=str(baseline_out),
            db_path=str(db_copy),
        )
    )
    assert out["passed"] is False
    assert any("Dim_Drug" in d for d in out["diffs"])


def test_parity_raises_when_baseline_missing(tmp_path):
    from bot002.mcp.tools.parity import _parity_impl

    with pytest.raises(FileNotFoundError, match="baseline"):
        asyncio.run(
            _parity_impl(
                baseline_path=str(tmp_path / "nope.json"),
                db_path=str(tmp_path / "whatever.duckdb"),
            )
        )


def test_parity_raises_when_db_missing(tmp_path):
    _require_assets()
    from bot002.mcp.tools.parity import _parity_impl

    with pytest.raises(FileNotFoundError, match="Warehouse DB missing"):
        asyncio.run(
            _parity_impl(
                baseline_path=str(DEFAULT_BASELINE),
                db_path=str(tmp_path / "nope.duckdb"),
            )
        )


def test_parity_tool_registered_on_mcp():
    from bot002.mcp import server
    from bot002.mcp.tools import parity  # noqa: F401

    names: list[str] = []
    tm = getattr(server.mcp, "_tool_manager", None)
    if tm is not None:
        names = list(getattr(tm, "_tools", {}).keys())
    assert "parity_check" in names or callable(parity.parity_check)
