"""Warehouse parity snapshot — capture + diff.

Usage:
    python -m bot002.etl.snapshot capture --out PATH
    python -m bot002.etl.snapshot diff    --baseline PATH [--db PATH]

Capture walks every audit-relevant table and records row counts, per-column
md5 hashes (stable under row insertion order via ORDER BY), per-country
match-type histograms, and price-stats percentiles. diff compares a fresh
capture against a captured-at-baseline snapshot and returns a structured
verdict; exit code is 1 when any diff is found so it slots into CI cleanly.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from bot002.config import BOT002_DATA_ROOT

TABLES = [
    "Dim_Drug",
    "Dim_ATC",
    "Fact_Pricing",
    "Detail_AU",
    "Detail_CN",
    "Detail_DE",
    "Detail_FR",
    "Detail_IT",
    "Detail_JP",
    "Detail_KR",
    "Detail_TW",
    "Detail_UK",
    "Detail_US",
    "Audit_Log",
]
COUNTRIES = ["AU", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US"]
PRIMARY_DB = BOT002_DATA_ROOT / "04_warehouse" / "master_database_v3.duckdb"


def _q(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def _column_hash(con: duckdb.DuckDBPyConnection, table: str) -> dict[str, str]:
    qtable = _q(table)
    cols = [r[0] for r in con.execute(f"DESCRIBE {qtable}").fetchall()]
    out: dict[str, str] = {}
    for c in cols:
        qc = _q(c)
        sql = (
            f"SELECT COALESCE(string_agg(CAST({qc} AS VARCHAR), '|' "
            f"ORDER BY {qc}), '') FROM {qtable}"
        )
        blob = con.execute(sql).fetchone()[0]
        out[c] = hashlib.md5(blob.encode("utf-8")).hexdigest()
    return out


def capture(db_path: Path | None = None) -> dict:
    target = Path(db_path) if db_path else PRIMARY_DB
    con = duckdb.connect(str(target), read_only=True)
    try:
        report: dict = {
            "captured_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "db_path": str(target),
            "tables": {},
            "per_country": {},
            "fact_price_stats": [],
        }
        for t in TABLES:
            row_count = con.execute(f"SELECT COUNT(*) FROM {_q(t)}").fetchone()[0]
            report["tables"][t] = {
                "row_count": row_count,
                "column_hash": _column_hash(con, t),
            }

        for c in COUNTRIES:
            total = con.execute(
                'SELECT COUNT(*) FROM "Fact_Pricing" WHERE Country=?', [c]
            ).fetchone()[0]
            unmapped = con.execute(
                "SELECT COUNT(*) FROM \"Fact_Pricing\" WHERE Country=? AND Drug_ID='UNMAPPED'",
                [c],
            ).fetchone()[0]
            hist = dict(
                con.execute(
                    'SELECT Match_Type, COUNT(*) FROM "Fact_Pricing" '
                    "WHERE Country=? GROUP BY Match_Type",
                    [c],
                ).fetchall()
            )
            report["per_country"][c] = {
                "total": total,
                "unmapped": unmapped,
                "unmapped_pct": round(100.0 * unmapped / total, 4) if total else 0.0,
                "match_type_histogram": hist,
            }

        stats = con.execute(
            """
            SELECT Country, Year,
                   MIN(Unit_Price_Raw), MAX(Unit_Price_Raw),
                   QUANTILE_CONT(Unit_Price_Raw, 0.5),
                   QUANTILE_CONT(Unit_Price_Raw, 0.95),
                   AVG(Unit_Price_Raw), COUNT(*)
            FROM "Fact_Pricing"
            WHERE Unit_Price_Raw IS NOT NULL
            GROUP BY Country, Year
            ORDER BY Country, Year
            """
        ).fetchall()
        report["fact_price_stats"] = [
            {
                "country": r[0],
                "year": r[1],
                "min": r[2],
                "max": r[3],
                "p50": r[4],
                "p95": r[5],
                "mean": r[6],
                "n": r[7],
            }
            for r in stats
        ]
    finally:
        con.close()
    return report


def diff(current: dict, baseline: dict) -> dict:
    """Compare a current capture vs baseline and return a verdict dict."""
    diffs: list[str] = []

    for t in TABLES:
        b = baseline.get("tables", {}).get(t)
        c = current.get("tables", {}).get(t)
        if b is None or c is None:
            diffs.append(f"[missing_table] {t} baseline={b is not None} current={c is not None}")
            continue
        if b["row_count"] != c["row_count"]:
            diffs.append(f"[row_count] {t}: baseline={b['row_count']} current={c['row_count']}")
        for col, h in b.get("column_hash", {}).items():
            if c.get("column_hash", {}).get(col) != h:
                diffs.append(f"[column_hash] {t}.{col} changed")

    for country, b in baseline.get("per_country", {}).items():
        c = current.get("per_country", {}).get(country, {})
        b_pct = b.get("unmapped_pct", 0.0)
        c_pct = c.get("unmapped_pct", -1.0)
        if abs(b_pct - c_pct) > 0.0001:
            diffs.append(f"[unmapped_pct] {country}: baseline={b_pct} current={c_pct}")

    return {
        "passed": len(diffs) == 0,
        "diffs": diffs,
        "baseline_ts": baseline.get("captured_at"),
        "current_ts": current.get("captured_at"),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bot002.etl.snapshot")
    sub = p.add_subparsers(dest="cmd", required=True)

    sc = sub.add_parser("capture", help="Write a snapshot to --out")
    sc.add_argument("--out", required=True, type=Path)
    sc.add_argument("--db", type=Path, default=None)

    sd = sub.add_parser("diff", help="Compare current DB against --baseline")
    sd.add_argument("--baseline", required=True, type=Path)
    sd.add_argument("--db", type=Path, default=None)

    args = p.parse_args(argv)

    if args.cmd == "capture":
        report = capture(args.db)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str))
        print(f"Wrote: {args.out}")
        return 0

    # diff
    baseline = json.loads(args.baseline.read_text())
    current = capture(args.db)
    result = diff(current, baseline)
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
