"""Read-only structured queries against BOT002 warehouse."""

from __future__ import annotations

from typing import Any

import sqlglot
from sqlglot import expressions as exp

from .connection import get_db

MAX_ROWS = 50_000
DEFAULT_LIMIT = 1000


class UnsafeSqlError(ValueError):
    """Raised when SQL fails the SELECT/CTE-only whitelist."""


def _validate_select_only(sql: str) -> exp.Expression:
    # Reject ATTACH/DETACH/COPY/EXPORT/IMPORT early (sqlglot sometimes models these
    # as Command or parses them in surprising ways across dialects).
    upper = sql.strip().upper()
    if upper.startswith(("ATTACH", "DETACH", "COPY", "EXPORT", "IMPORT", "PRAGMA")):
        raise UnsafeSqlError(f"Forbidden statement: {upper.split()[0]}")
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except Exception as e:
        raise UnsafeSqlError(f"Unparseable SQL: {e}") from e
    if not isinstance(tree, (exp.Select, exp.Union, exp.Subquery, exp.With)):
        raise UnsafeSqlError(f"Only SELECT/CTE/UNION allowed; got {type(tree).__name__}")
    # Reject any forbidden node type anywhere in the tree
    # sqlglot 30.x renamed `AlterTable` to `Alter`; support either.
    alter_cls = getattr(exp, "Alter", None) or getattr(exp, "AlterTable", None)
    forbidden = tuple(
        cls
        for cls in (
            exp.Insert,
            exp.Update,
            exp.Delete,
            exp.Drop,
            exp.Create,
            alter_cls,
            exp.Pragma,
            exp.Command,
        )
        if cls is not None
    )
    for node in tree.walk():
        if isinstance(node, forbidden):
            raise UnsafeSqlError(f"Forbidden statement type: {type(node).__name__}")
    return tree


def run_safe_query(sql: str, limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
    """Execute a read-only SQL with security wrappers."""
    _validate_select_only(sql)
    effective_limit = min(limit, MAX_ROWS)
    # Append LIMIT if absent (case-insensitive surface check)
    sql_upper = sql.upper()
    sql_to_run = sql if " LIMIT " in sql_upper else f"{sql.rstrip(';')} LIMIT {effective_limit}"

    con = get_db()
    try:
        cur = con.execute(sql_to_run)
        cols = [d[0] for d in cur.description]
        raw = cur.fetchmany(MAX_ROWS + 1)
    finally:
        con.close()

    truncated = len(raw) > MAX_ROWS
    rows = [dict(zip(cols, r, strict=False)) for r in raw[:MAX_ROWS]]
    return {"rows": rows, "row_count": len(rows), "truncated": truncated}


def list_drugs(
    keyword: str | None = None,
    atc_code: str | None = None,
    country: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Search Dim_Drug with optional filters.

    Returns rows with a lowercased `drug_id` key (alias of Dim_Drug.Drug_ID)
    so downstream callers don't have to track column casing.
    """
    where = []
    params: list[Any] = []
    if keyword:
        where.append("LOWER(generic_name_en) LIKE LOWER(?)")
        params.append(f"%{keyword}%")
    if atc_code:
        where.append("atc_code = ?")
        params.append(atc_code)
    where_clause = f"WHERE {' AND '.join(where)}" if where else ""
    sql = (
        "SELECT Drug_ID AS drug_id, generic_name_en, generic_name_cn, "
        "brand_name_global, manufacturer, atc_code "
        f"FROM Dim_Drug {where_clause} LIMIT ?"
    )
    params.append(limit)
    con = get_db()
    try:
        cur = con.execute(sql, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r, strict=False)) for r in cur.fetchall()]
    finally:
        con.close()


def get_pricing_panel(
    drug_id: str,
    countries: list[str],
    currency: str = "USD",
    apply_ppp: bool = False,
) -> list[dict[str, Any]]:
    """Return Fact_Pricing rows for a drug across given countries.

    Note: warehouse columns are `Drug_ID` and `Country` (capitalised).
    We keep the parameter names lowercased to match the spec surface.
    """
    placeholders = ",".join("?" for _ in countries)
    sql = f"SELECT * FROM Fact_Pricing WHERE Drug_ID = ? AND Country IN ({placeholders})"
    params: list[Any] = [drug_id, *countries]
    con = get_db()
    try:
        cur = con.execute(sql, params)
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r, strict=False)) for r in cur.fetchall()]
    finally:
        con.close()
    # FX/PPP application is delegated to analytics/ in C4; for now return raw.
    return rows
