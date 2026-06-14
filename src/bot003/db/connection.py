"""Read-only DuckDB connection to BOT002 warehouse.

Failure modes are funneled through :class:`WarehouseUnavailable` so the
dashboard's ``internal_error_response`` helper can translate them to a
structured ``503`` envelope (see ``dashboard/_util.py``) — every route's
generic ``except Exception`` branch picks this up automatically. Without
this, a missing/locked/empty warehouse file shows up as an opaque 500
across all 39 ``/api/*`` endpoints.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb

from bot003.config import SETTINGS


class WarehouseUnavailable(RuntimeError):
    """Raised when the BOT002 DuckDB warehouse cannot be opened.

    Carries the underlying path so the 503 envelope can surface a short
    operator-facing hint without leaking implementation details to the
    client. The HTTP response itself never embeds the path — the dashboard
    layer in ``dashboard/_util.py::internal_error_response`` reads
    ``reason`` only and logs ``path`` server-side.

    Lives in ``bot003.db`` (not the dashboard layer) so any consumer of the
    warehouse — Flask routes, MCP tools, CLI scripts — can ``except`` this
    without dragging Flask in.
    """

    def __init__(self, path: str | None = None, reason: str = "warehouse_unavailable") -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"warehouse unavailable: {reason} (path={path})")


def get_db() -> duckdb.DuckDBPyConnection:
    """Return a fresh read-only connection. Caller closes.

    Raises :class:`WarehouseUnavailable` (a subclass of ``RuntimeError``) when:
      - the configured ``SETTINGS.bot002_db_path`` doesn't exist on disk, or
      - the path exists but ``duckdb.connect(..., read_only=True)`` fails
        (corrupted file, no read perms, file held by an exclusive writer).

    Routes don't need to catch this explicitly — the existing
    ``except Exception: return internal_error_response()`` pattern across
    the dashboard already routes WarehouseUnavailable to the 503 envelope.
    """
    path = SETTINGS.bot002_db_path
    if not Path(path).exists():
        raise WarehouseUnavailable(path=path, reason="warehouse_missing")
    try:
        return duckdb.connect(path, read_only=True)
    except duckdb.Error as exc:  # pragma: no cover - exercised manually
        raise WarehouseUnavailable(path=path, reason="warehouse_open_failed") from exc


@contextmanager
def connection() -> Iterator[duckdb.DuckDBPyConnection]:
    """Context-manager wrapper around :func:`get_db` that always closes.

    Routes that don't need to hold the connection across ``yield`` boundaries
    can use::

        with connection() as con:
            ...

    instead of the verbose ``con = get_db(); try: ... finally: con.close()``
    pattern. ``get_db`` is preserved for callers that need fine-grained
    lifecycle control or post-close diagnostics.
    """
    con = get_db()
    try:
        yield con
    finally:
        con.close()
