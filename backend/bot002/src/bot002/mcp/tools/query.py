"""MCP tool: query_warehouse.

Read-only SQL passthrough over the warehouse DuckDB. Guards:
  - lead keyword must be SELECT / WITH / SHOW / DESCRIBE / PRAGMA
  - any mutation keyword anywhere in the statement is rejected
  - SQL length cap + result row cap
  - connection is always opened read-only
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb

from bot002.etl import warehouse_builder as wb
from bot002.mcp.server import mcp

MAX_SQL_LEN = 32 * 1024
DEFAULT_LIMIT = 1000
MAX_LIMIT = 100_000

ALLOWED_LEAD = re.compile(r"^\s*(SELECT|WITH|SHOW|DESCRIBE|PRAGMA)\b", re.IGNORECASE)
DENY_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|COPY|TRUNCATE|REPLACE|MERGE|VACUUM)\b",
    re.IGNORECASE,
)


def _check_sql(sql: str) -> None:
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("sql must be a non-empty string")
    if len(sql) > MAX_SQL_LEN:
        raise ValueError(f"SQL too long: {len(sql)} > {MAX_SQL_LEN}")
    if not ALLOWED_LEAD.match(sql):
        raise ValueError("Only SELECT / WITH / SHOW / DESCRIBE / PRAGMA statements allowed")
    if DENY_PATTERN.search(sql):
        raise ValueError("Forbidden keyword in SQL (mutations disallowed)")


async def _query_impl(
    sql: str,
    limit: int = DEFAULT_LIMIT,
    db_path: str | None = None,
) -> dict:
    _check_sql(sql)
    capped_limit = max(1, min(int(limit), MAX_LIMIT))

    target = Path(db_path) if db_path else wb.PRIMARY_DB
    if not target.exists():
        raise FileNotFoundError(f"Warehouse DB missing: {target}")

    con = duckdb.connect(str(target), read_only=True)
    try:
        rel = con.execute(sql)
        cols = [c[0] for c in rel.description] if rel.description else []
        rows = rel.fetchmany(capped_limit)
    finally:
        con.close()

    return {
        "db_path": str(target),
        "columns": cols,
        "rows": [list(r) for r in rows],
        "row_count": len(rows),
        "limit_applied": capped_limit,
    }


@mcp.tool()
async def query_warehouse(sql: str, limit: int = DEFAULT_LIMIT) -> dict:
    """Run a read-only SQL query against the warehouse and return rows.

    Accepts SELECT / WITH / SHOW / DESCRIBE / PRAGMA only. Any statement
    containing INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, ATTACH,
    DETACH, COPY, TRUNCATE, REPLACE, MERGE, or VACUUM is rejected.

    Args:
        sql: The SQL statement to run.
        limit: Row cap applied via ``fetchmany``; default 1000, max 100000.

    Returns:
        Dict with ``columns``, ``rows`` (list of lists), ``row_count``,
        ``limit_applied``, and ``db_path``.
    """
    return await _query_impl(sql=sql, limit=limit)
