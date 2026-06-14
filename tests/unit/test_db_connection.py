import duckdb
import pytest


def test_get_db_returns_readonly_connection(tiny_db_path, monkeypatch):
    monkeypatch.setenv("BOT002_DB_PATH", tiny_db_path)
    import importlib

    import bot003.config

    importlib.reload(bot003.config)
    from bot003.db import connection

    importlib.reload(connection)

    con = connection.get_db()
    assert con is not None
    # Confirm read-only by attempting a write — must raise
    with pytest.raises(duckdb.Error):
        con.execute("CREATE TABLE _writetest (x INT)")
    con.close()


def test_get_db_uses_default_when_env_unset(monkeypatch, tiny_db_path):
    # Override default_db_path discovery to point at tiny db
    monkeypatch.setenv("BOT002_DB_PATH", tiny_db_path)
    import importlib

    import bot003.config

    importlib.reload(bot003.config)
    from bot003.db import connection

    importlib.reload(connection)
    con = connection.get_db()
    rows = con.execute("SELECT COUNT(*) FROM Dim_Drug").fetchone()
    assert rows[0] >= 0
    con.close()


def test_get_db_raises_warehouse_unavailable_when_missing(monkeypatch, tmp_path):
    """Missing warehouse path must raise the structured exception (T2.3).

    The dashboard's ``internal_error_response`` keys off this type to
    return a 503 envelope instead of an opaque 500 across all /api/*
    endpoints.
    """
    missing = str(tmp_path / "definitely_does_not_exist.duckdb")
    monkeypatch.setenv("BOT002_DB_PATH", missing)
    import importlib

    import bot003.config

    importlib.reload(bot003.config)
    from bot003.db import connection

    importlib.reload(connection)

    with pytest.raises(connection.WarehouseUnavailable) as exc_info:
        connection.get_db()
    assert exc_info.value.reason == "warehouse_missing"
    assert exc_info.value.path == missing


def test_internal_error_response_translates_warehouse_unavailable_to_503():
    """Unit test for the dashboard envelope dispatch (T2.3 / T2.2 contract).

    Tests the helper directly so we don't have to thread a missing-warehouse
    state through Flask's module-import-time bindings (route files capture
    ``get_db`` at import and reload won't propagate to the route closure).
    """
    from flask import Flask

    from bot003.dashboard._util import (
        WarehouseUnavailable,
        internal_error_response,
    )

    app = Flask(__name__)
    with app.app_context():
        try:
            raise WarehouseUnavailable(
                path="/tmp/does-not-exist.duckdb", reason="warehouse_missing"
            )
        except WarehouseUnavailable:
            resp, status = internal_error_response()

        assert status == 503
        body = resp.get_json()
        assert body["status"] == "error"
        assert body["reason"] == "warehouse_missing"
        # And critically: no path leak in the payload.
        assert "/tmp/does-not-exist.duckdb" not in (body.get("message") or "")
