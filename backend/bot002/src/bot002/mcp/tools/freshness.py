"""MCP tool: inspect_freshness.

Returns a per-country freshness report plus warehouse row counts. Signals
come from filesystem mtimes (raw snapshots, staging) and Audit_Log
(merge events). Every source is optional — missing dirs/tables yield
None rather than raising, so the tool can run before bootstrap or after
partial ingestion.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import duckdb

from bot002.etl import warehouse_builder as wb
from bot002.mcp.server import mcp
from bot002.mcp.tools import _common

_COUNTRIES_ORDERED = (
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
)


def _latest_mtime_iso(path: Path) -> str | None:
    if not path.exists():
        return None
    files = [f for f in path.rglob("*") if f.is_file()]
    if not files:
        return None
    ts = max(f.stat().st_mtime for f in files)
    return datetime.fromtimestamp(ts, tz=UTC).isoformat().replace("+00:00", "Z")


def _country_raw_dir(country: str) -> Path | None:
    """Newest bot001 snapshot subdir for the given country, or None."""
    raw_root = _common.RAW_DIR
    if not raw_root.exists():
        return None
    candidates = sorted(p / country for p in raw_root.iterdir() if (p / country).is_dir())
    return candidates[-1] if candidates else None


async def _inspect_freshness_impl(db_path: str | None = None) -> dict:
    target = Path(db_path) if db_path else wb.PRIMARY_DB

    per_country: dict[str, dict] = {}
    for c in _COUNTRIES_ORDERED:
        raw_dir = _country_raw_dir(c)
        per_country[c] = {
            "last_synced": _latest_mtime_iso(raw_dir) if raw_dir else None,
            "last_resolved": _latest_mtime_iso(_common.STAGING_DIR / "resolved" / c),
            "last_priced": _latest_mtime_iso(_common.STAGING_DIR / "priced" / c),
            "last_merged": None,
            "last_merge_rows": None,
        }

    warehouse_table_stats: dict[str, int] = {}
    audit_rows: list[tuple] = []
    if target.exists():
        con = duckdb.connect(str(target), read_only=True)
        try:
            for t in ["Dim_Drug", "Dim_ATC", "Fact_Pricing", "Audit_Log"] + [
                f"Detail_{c}" for c in _COUNTRIES_ORDERED
            ]:
                try:
                    warehouse_table_stats[t] = con.execute(
                        f'SELECT COUNT(*) FROM "{t}"'
                    ).fetchone()[0]
                except duckdb.CatalogException:
                    warehouse_table_stats[t] = -1

            try:
                audit_rows = con.execute(
                    """
                    SELECT country, MAX(timestamp) AS ts,
                           SUM(affected_rows) AS rows
                    FROM Audit_Log
                    WHERE action = 'MERGE_COUNTRY'
                    GROUP BY country
                    """
                ).fetchall()
            except duckdb.CatalogException:
                audit_rows = []
        finally:
            con.close()

    for country, ts, rows in audit_rows:
        if country in per_country:
            per_country[country]["last_merged"] = ts.isoformat() if ts is not None else None
            per_country[country]["last_merge_rows"] = int(rows) if rows is not None else None

    return {
        "warehouse_path": str(target),
        "warehouse_exists": target.exists(),
        "per_country": per_country,
        "warehouse_table_stats": warehouse_table_stats,
    }


@mcp.tool()
async def inspect_freshness() -> dict:
    """Return a per-country freshness + warehouse-size report.

    Fields per country: ``last_synced`` (mtime of newest raw snapshot),
    ``last_resolved`` / ``last_priced`` (mtime of newest staging parquet),
    and ``last_merged`` / ``last_merge_rows`` (from Audit_Log).
    """
    return await _inspect_freshness_impl()
