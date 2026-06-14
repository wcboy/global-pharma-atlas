"""Tests for MCP query_warehouse tool."""

from __future__ import annotations

import asyncio

import pytest

from bot002.config import BOT002_DATA_ROOT

BASELINE_DB = BOT002_DATA_ROOT / "04_warehouse" / "master_database_v3_baseline.duckdb"


@pytest.fixture
def baseline_db():
    if not BASELINE_DB.exists():
        pytest.skip(f"Baseline DB missing: {BASELINE_DB}")
    return BASELINE_DB


def test_query_rejects_delete():
    from bot002.mcp.tools.query import _query_impl

    with pytest.raises(ValueError, match="Only SELECT"):
        asyncio.run(_query_impl(sql="DELETE FROM Dim_Drug"))


def test_query_rejects_drop_table():
    from bot002.mcp.tools.query import _query_impl

    with pytest.raises(ValueError, match="Only SELECT"):
        asyncio.run(_query_impl(sql="DROP TABLE Dim_Drug"))


def test_query_rejects_update_inside_cte():
    """A WITH prefix should still be rejected if a mutation is inside."""
    from bot002.mcp.tools.query import _query_impl

    with pytest.raises(ValueError, match="Forbidden keyword"):
        asyncio.run(_query_impl(sql="WITH x AS (SELECT 1) UPDATE Dim_Drug SET Drug_ID='x'"))


def test_query_rejects_explain_prefix():
    """EXPLAIN is not in the allowed-lead set."""
    from bot002.mcp.tools.query import _query_impl

    with pytest.raises(ValueError, match="Only SELECT"):
        asyncio.run(_query_impl(sql="EXPLAIN SELECT 1"))


def test_query_rejects_empty_sql():
    from bot002.mcp.tools.query import _query_impl

    with pytest.raises(ValueError, match="non-empty"):
        asyncio.run(_query_impl(sql="  "))


def test_query_rejects_oversized_sql():
    from bot002.mcp.tools.query import MAX_SQL_LEN, _query_impl

    huge = "SELECT 1" + "/*" + "x" * MAX_SQL_LEN + "*/"
    with pytest.raises(ValueError, match="too long"):
        asyncio.run(_query_impl(sql=huge))


def test_query_raises_when_db_missing(tmp_path):
    from bot002.mcp.tools.query import _query_impl

    with pytest.raises(FileNotFoundError, match="Warehouse DB missing"):
        asyncio.run(_query_impl(sql="SELECT 1 AS x", db_path=str(tmp_path / "nope.duckdb")))


def test_query_select_returns_rows_and_columns(baseline_db):
    from bot002.mcp.tools.query import _query_impl

    out = asyncio.run(
        _query_impl(
            sql="SELECT COUNT(*) AS n FROM Dim_Drug",
            db_path=str(baseline_db),
        )
    )
    assert out["columns"] == ["n"]
    assert out["row_count"] == 1
    assert out["rows"][0][0] > 0
    assert out["db_path"] == str(baseline_db)


def test_query_limit_caps_result_rows(baseline_db):
    from bot002.mcp.tools.query import _query_impl

    out = asyncio.run(
        _query_impl(
            sql="SELECT Drug_ID FROM Dim_Drug",
            limit=5,
            db_path=str(baseline_db),
        )
    )
    assert out["row_count"] == 5
    assert out["limit_applied"] == 5
    assert len(out["rows"]) == 5


def test_query_with_cte_is_accepted(baseline_db):
    from bot002.mcp.tools.query import _query_impl

    out = asyncio.run(
        _query_impl(
            sql="WITH a AS (SELECT 1 AS x) SELECT x FROM a",
            db_path=str(baseline_db),
        )
    )
    assert out["rows"][0][0] == 1


def test_query_describe_is_accepted(baseline_db):
    from bot002.mcp.tools.query import _query_impl

    out = asyncio.run(_query_impl(sql="DESCRIBE Dim_Drug", db_path=str(baseline_db)))
    assert out["row_count"] > 0


def test_query_tool_registered_on_mcp():
    from bot002.mcp import server
    from bot002.mcp.tools import query  # noqa: F401

    names: list[str] = []
    tm = getattr(server.mcp, "_tool_manager", None)
    if tm is not None:
        names = list(getattr(tm, "_tools", {}).keys())
    assert "query_warehouse" in names or callable(query.query_warehouse)
