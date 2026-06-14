"""CORS hardening tests for the dashboard backend."""

import importlib
import os


def _client(allowed: str):
    os.environ["BOT003_CORS_ORIGINS"] = allowed
    import bot003.config

    importlib.reload(bot003.config)
    import bot003.db.connection

    importlib.reload(bot003.db.connection)
    from bot003.dashboard import app as app_mod

    importlib.reload(app_mod)
    return app_mod.create_app().test_client()


def test_allowed_origin_gets_cors_header(tiny_db_path):
    os.environ["BOT002_DB_PATH"] = tiny_db_path
    c = _client("http://localhost:5173")
    r = c.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"


def test_disallowed_origin_no_cors_header(tiny_db_path):
    os.environ["BOT002_DB_PATH"] = tiny_db_path
    c = _client("http://localhost:5173")
    r = c.get("/api/health", headers={"Origin": "http://evil.com"})
    assert r.headers.get("Access-Control-Allow-Origin") not in ("http://evil.com", "*")
