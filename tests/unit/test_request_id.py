"""Tests for X-Request-ID hooks (T4.5)."""

from __future__ import annotations

import importlib

import pytest


@pytest.fixture()
def app(monkeypatch, tiny_db_path):
    monkeypatch.setenv("BOT002_DB_PATH", tiny_db_path)
    import bot003.config

    importlib.reload(bot003.config)
    from bot003.dashboard.app import create_app

    return create_app()


def test_response_includes_generated_request_id(app):
    client = app.test_client()
    resp = client.get("/api/health")
    assert resp.status_code == 200
    rid = resp.headers.get("X-Request-ID")
    assert rid
    assert len(rid) == 32


def test_inbound_request_id_is_echoed(app):
    client = app.test_client()
    inbound = "a" * 32
    resp = client.get("/api/health", headers={"X-Request-ID": inbound})
    assert resp.headers.get("X-Request-ID") == inbound
