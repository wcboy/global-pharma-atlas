"""MCP tool: validate_contract.

Runs the five contract-validator checks (schema, row counts, constraints,
baselines, cross-country) against the warehouse DuckDB and returns a
structured ValidationResult as JSON. Intended as the post-merge gate.
"""

from __future__ import annotations

import io
from contextlib import redirect_stdout
from pathlib import Path

import duckdb
import yaml

from bot002.etl import contract_validator as cv
from bot002.mcp.server import mcp


async def _validate_impl(
    db_path: str | None = None,
    baselines_path: str | None = None,
) -> dict:
    db = Path(db_path) if db_path else cv.DEFAULT_DB
    baselines_file = Path(baselines_path) if baselines_path else cv.DEFAULT_BASELINES
    if not db.exists():
        raise FileNotFoundError(f"Warehouse DB missing: {db}")
    if not baselines_file.exists():
        raise FileNotFoundError(f"Baselines YAML missing: {baselines_file}")

    with open(baselines_file, encoding="utf-8") as f:
        baselines = yaml.safe_load(f)

    con = duckdb.connect(str(db), read_only=True)
    vr = cv.ValidationResult()
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            cv.validate_schema(con, vr)
            cv.validate_row_counts(con, vr)
            cv.validate_constraints(con, vr)
            cv.validate_baselines(con, baselines, vr)
            cv.validate_cross_country(con, baselines, vr)
    finally:
        con.close()

    return {
        "db_path": str(db),
        "baselines_path": str(baselines_file),
        "passed": vr.failed == 0,
        "pass_count": vr.passed,
        "fail_count": vr.failed,
        "warn_count": vr.warnings,
        "checks": vr.checks,
        "log": buf.getvalue(),
    }


@mcp.tool()
async def validate_contract(
    db_path: str | None = None,
    baselines_path: str | None = None,
) -> dict:
    """Run all quality-contract validators against the warehouse.

    Args:
        db_path: Override for warehouse DuckDB path (default: PRIMARY_DB).
        baselines_path: Override for quality_baselines.yaml (default in
            BOT002 02_dictionaries/contracts).

    Returns:
        `passed`, `pass_count`, `fail_count`, `warn_count`, the full `checks`
        list (name/status/detail per validator), and stdout `log`.
    """
    return await _validate_impl(db_path=db_path, baselines_path=baselines_path)
