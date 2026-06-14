"""MCP tool: parity_check.

Thin async wrapper around ``bot002.etl.snapshot.capture`` + ``diff``.
Compares the current warehouse against a captured baseline JSON and
returns the verdict dict (``passed`` / ``diffs``). Defaults to the
baseline checked in at ``03_staging/parity/baseline_20260417.json``.
"""

from __future__ import annotations

import json
from pathlib import Path

from bot002.config import BOT002_DATA_ROOT
from bot002.etl import snapshot
from bot002.etl import warehouse_builder as wb
from bot002.mcp.server import mcp

DEFAULT_BASELINE = BOT002_DATA_ROOT / "03_staging" / "parity" / "baseline_20260417.json"


async def _parity_impl(
    baseline_path: str | None = None,
    db_path: str | None = None,
) -> dict:
    base = Path(baseline_path) if baseline_path else DEFAULT_BASELINE
    if not base.exists():
        raise FileNotFoundError(f"Parity baseline not found: {base}")

    target = Path(db_path) if db_path else wb.PRIMARY_DB
    if not target.exists():
        raise FileNotFoundError(f"Warehouse DB missing: {target}")

    baseline = json.loads(base.read_text())
    current = snapshot.capture(db_path=target)
    verdict = snapshot.diff(current, baseline)
    verdict["baseline_path"] = str(base)
    verdict["db_path"] = str(target)
    return verdict


@mcp.tool()
async def parity_check(
    baseline_path: str | None = None,
) -> dict:
    """Compare the current warehouse snapshot against a baseline JSON.

    Args:
        baseline_path: Optional baseline file. Defaults to
            ``03_staging/parity/baseline_20260417.json``.

    Returns:
        Dict with ``passed`` (bool), ``diffs`` (list of strings),
        ``baseline_ts``, ``current_ts``, ``baseline_path``, ``db_path``.
    """
    return await _parity_impl(baseline_path=baseline_path)
