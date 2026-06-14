"""Shared helpers for dashboard route blueprints.

- ``sanitize_nan`` / ``sanitize_row``: replace pandas NA / NaN / Inf with
  ``None`` so ``jsonify`` can serialize without blowing up. The pandas
  ``isna`` check is required because DuckDB returns nullable Int64/Float64
  as ``pandas.NA``, which slips through a plain ``math.isnan`` test.
- ``df_to_records``: shortcut for the ``[sanitize_row(r) for r in
  df.to_dict(orient="records")]`` pattern that recurs in ~30 places.
- ``fact_column_expr``: COALESCE expression generator for optional
  ``Fact_Pricing`` columns; used by drugs/pricing endpoints whose SQL
  must degrade gracefully when the warehouse schema is missing newer
  columns.
- ``validation_error_response`` (422) / ``internal_error_response`` (500) /
  ``service_unavailable_response`` (503): the three canonical JSON error
  envelopes used by every route. ``internal_error_response`` uses
  ``logger.exception`` so the root cause shows up in ``logs/`` even though
  the client only sees a generic message.
- ``WarehouseUnavailable`` (re-exported from ``bot003.db.connection``):
  raised by ``db.connection`` when the BOT002 DuckDB file can't be opened.
  Routes typically don't catch it explicitly; ``internal_error_response``
  recognises it and translates to a 503 envelope.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from flask import jsonify

from bot003.db.connection import WarehouseUnavailable

if TYPE_CHECKING:
    import duckdb
    import pandas as pd


logger = logging.getLogger("bot003.dashboard")


__all__ = [
    "WarehouseUnavailable",
    "df_to_records",
    "fact_column_expr",
    "internal_error_response",
    "sanitize_nan",
    "sanitize_row",
    "service_unavailable_response",
    "validation_error_response",
]


def sanitize_nan(val: Any) -> Any:
    """Replace pandas NA / NaN / Inf with ``None`` for JSON serialization.

    Wider net than a plain ``math.isnan`` check: DuckDB returns nullable
    Int64/Float64 as ``pandas.NA``, which is not a float and would slip
    through. ``pd.isna`` handles ``pd.NA``, ``NaT``, NumPy NaNs, and
    Python ``float('nan')`` uniformly; the ``math.isinf`` branch catches
    +/- infinity that ``pd.isna`` lets through.
    """
    if val is None:
        return None
    try:
        # Import lazily so a missing pandas (in case helpers are reused
        # outside the dashboard) doesn't break the fallback path.
        import pandas as _pd

        if _pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    except ImportError:  # pragma: no cover - pandas is a hard dep of the dashboard
        pass
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return None
    return val


def sanitize_row(row: Mapping[str, Any]) -> dict:
    return {k: sanitize_nan(v) for k, v in row.items()}


def df_to_records(df: pd.DataFrame) -> list[dict]:
    """``df.to_dict(orient="records")`` plus per-cell NaN/NA cleanup."""
    return [sanitize_row(r) for r in df.to_dict(orient="records")]


def fact_column_expr(con: duckdb.DuckDBPyConnection, column: str, fallback_sql: str) -> str:
    """Return ``COALESCE(f.<column>, <fallback>)`` when ``column`` exists on
    ``Fact_Pricing``, otherwise return ``fallback_sql`` verbatim.

    Used by drugs / pricing endpoints whose SQL must work against both
    older and newer warehouse schemas (e.g. when a column was added in
    a later migration but the deployed DuckDB file predates it). Was
    previously copy-pasted in ``drugs.py`` and ``pricing.py``.
    """
    cols = {row[1] for row in con.execute("PRAGMA table_info('Fact_Pricing')").fetchall()}
    if column in cols:
        return f"COALESCE(f.{column}, {fallback_sql})"
    return fallback_sql


def validation_error_response(err):
    """Build a 422 response body from a pydantic ValidationError."""
    return jsonify({"error": err.errors()}), 422


def service_unavailable_response(reason: str = "warehouse_unavailable"):
    """503 envelope for situations where downstream infrastructure is missing.

    The ``reason`` slug is operator-facing and stable (UI surfaces it as an
    error banner string); it must not contain user input or file paths.
    """
    return (
        jsonify({"status": "error", "reason": reason, "message": "service unavailable"}),
        503,
    )


def internal_error_response():
    """Generic 500 envelope, with full exception context logged.

    Call this from inside an ``except`` block. ``logger.exception`` reads the
    active exception via ``sys.exc_info`` and emits a structured stack trace
    to the configured handler (``logs/bot003-dashboard.log`` in deployment,
    stderr in dev). The client only ever sees ``{"status": "error",
    "message": "internal error"}`` — paths and stack frames stay server-side.

    Recognises :class:`WarehouseUnavailable` and translates it to a 503 via
    :func:`service_unavailable_response` so warehouse-missing scenarios don't
    show up as opaque 500s in the dashboard.
    """
    import sys

    exc = sys.exc_info()[1]
    if isinstance(exc, WarehouseUnavailable):
        # 503 path: still useful to log, but at warning level — this is an
        # operational state, not a code bug.
        logger.warning("warehouse unavailable: reason=%s path=%s", exc.reason, exc.path)
        return service_unavailable_response(exc.reason)
    logger.exception("dashboard route raised an unhandled exception")
    return jsonify({"status": "error", "message": "internal error"}), 500
