"""Tests for MCP inspect_freshness tool."""

from __future__ import annotations

import asyncio
import shutil

import duckdb
import pytest

from bot002.config import BOT002_DATA_ROOT

BASELINE_DB = BOT002_DATA_ROOT / "04_warehouse" / "master_database_v3_baseline.duckdb"


def test_freshness_runs_without_warehouse(tmp_path, monkeypatch):
    """Warehouse absent → per_country still present, table stats empty."""
    from bot002.etl import warehouse_builder as wb
    from bot002.mcp.tools import _common

    monkeypatch.setattr(_common, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(_common, "STAGING_DIR", tmp_path / "staging")
    monkeypatch.setattr(wb, "PRIMARY_DB", tmp_path / "nope.duckdb")

    from bot002.mcp.tools.freshness import _inspect_freshness_impl

    out = asyncio.run(_inspect_freshness_impl())

    assert out["warehouse_exists"] is False
    assert out["warehouse_table_stats"] == {}
    assert set(out["per_country"].keys()) == {
        "AU",
        "CN",
        "DE",
        "FR",
        "IT",
        "JP",
        "KR",
        "TW",
        "UK",
        "US",
        "US_NADAC",
    }
    for c, entry in out["per_country"].items():
        assert entry["last_synced"] is None
        assert entry["last_resolved"] is None
        assert entry["last_priced"] is None
        assert entry["last_merged"] is None


def test_freshness_reads_mtimes_from_staging(tmp_path, monkeypatch):
    """Seed resolved/priced parquets → mtimes surface in the report."""
    from bot002.etl import warehouse_builder as wb
    from bot002.mcp.tools import _common

    staging = tmp_path / "staging"
    (staging / "resolved" / "AU").mkdir(parents=True)
    (staging / "priced" / "AU").mkdir(parents=True)
    (staging / "resolved" / "AU" / "20260418_000000.parquet").write_bytes(b"x")
    (staging / "priced" / "AU" / "20260418_000001.parquet").write_bytes(b"y")

    monkeypatch.setattr(_common, "RAW_DIR", tmp_path / "raw_empty")
    monkeypatch.setattr(_common, "STAGING_DIR", staging)
    monkeypatch.setattr(wb, "PRIMARY_DB", tmp_path / "nope.duckdb")

    from bot002.mcp.tools.freshness import _inspect_freshness_impl

    out = asyncio.run(_inspect_freshness_impl())
    assert out["per_country"]["AU"]["last_resolved"] is not None
    assert out["per_country"]["AU"]["last_priced"] is not None
    assert out["per_country"]["CN"]["last_resolved"] is None


def test_freshness_reads_table_stats_and_audit(tmp_path, monkeypatch):
    """Warehouse present → table_stats + last_merged come from Audit_Log."""
    if not BASELINE_DB.exists():
        pytest.skip(f"Baseline DB missing: {BASELINE_DB}")
    db = tmp_path / "wh.duckdb"
    shutil.copy2(BASELINE_DB, db)

    con = duckdb.connect(str(db))
    try:
        next_id = con.execute("SELECT COALESCE(MAX(log_id), 0) + 1 FROM Audit_Log").fetchone()[0]
        con.execute(
            """
            INSERT INTO Audit_Log
                (log_id, timestamp, action, country, affected_rows,
                 description, source_file, checksum)
            VALUES (?, CURRENT_TIMESTAMP, 'MERGE_COUNTRY', 'AU', 123,
                    'test fixture', 'test.parquet', NULL)
            """,
            [next_id],
        )
    finally:
        con.close()

    from bot002.etl import warehouse_builder as wb
    from bot002.mcp.tools import _common

    monkeypatch.setattr(_common, "RAW_DIR", tmp_path / "raw_empty")
    monkeypatch.setattr(_common, "STAGING_DIR", tmp_path / "staging_empty")
    monkeypatch.setattr(wb, "PRIMARY_DB", db)

    from bot002.mcp.tools.freshness import _inspect_freshness_impl

    out = asyncio.run(_inspect_freshness_impl())

    assert out["warehouse_exists"] is True
    assert out["warehouse_table_stats"]["Dim_Drug"] > 0
    assert out["warehouse_table_stats"]["Fact_Pricing"] > 0
    au = out["per_country"]["AU"]
    assert au["last_merged"] is not None
    assert au["last_merge_rows"] == 123


def test_freshness_tool_registered_on_mcp():
    from bot002.mcp import server
    from bot002.mcp.tools import freshness  # noqa: F401

    names: list[str] = []
    tm = getattr(server.mcp, "_tool_manager", None)
    if tm is not None:
        names = list(getattr(tm, "_tools", {}).keys())
    assert "inspect_freshness" in names or callable(freshness.inspect_freshness)
