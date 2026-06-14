"""Integration test for the dashboard /api/health endpoint."""

import importlib


def test_health_endpoint_returns_200(monkeypatch, tiny_db_path):
    monkeypatch.setenv("BOT002_DB_PATH", tiny_db_path)
    import bot003.config

    importlib.reload(bot003.config)
    # Reload db.connection so it re-imports SETTINGS
    import bot003.db.connection

    importlib.reload(bot003.db.connection)
    from bot003.dashboard.app import create_app

    app = create_app()
    client = app.test_client()
    r = client.get("/api/health")
    assert r.status_code == 200
    assert "fact_records" in r.get_json().get("metrics", {})
