"""Health endpoint — simple DB connectivity + record counts.

Behaviour matrix:
- Warehouse opens + metrics enabled: ``200 {"status":"healthy", metrics:{...}}``.
- Warehouse opens + metrics disabled: ``200 {"status":"healthy", metrics:{}}``.
- Warehouse path missing / unreadable: ``503 {"status":"error",
  "reason":"warehouse_unavailable", ...}`` — the same envelope every other
  route returns, so the frontend's offline banner renders consistently.
- Anything else: ``500`` with the exception logged server-side.
"""

from __future__ import annotations

from flask import Blueprint, jsonify

from bot003.config import SETTINGS
from bot003.db import get_db

from .._util import internal_error_response

bp = Blueprint("health", __name__)


@bp.route("/api/health", methods=["GET"])
def health():
    try:
        con = get_db()
        try:
            if SETTINGS.expose_db_metrics:
                fact = con.execute("SELECT COUNT(*) FROM Fact_Pricing").fetchone()[0]
                drugs = con.execute("SELECT COUNT(*) FROM Dim_Drug").fetchone()[0]
                metrics = {"fact_records": fact, "unique_drugs": drugs}
            else:
                metrics = {}
        finally:
            con.close()
        return jsonify({"status": "healthy", "metrics": metrics})
    except Exception:
        # internal_error_response routes WarehouseUnavailable → 503,
        # everything else → logged 500. No path / stack-trace leakage.
        return internal_error_response()
