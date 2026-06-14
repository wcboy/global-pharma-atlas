"""Unit tests for the write-endpoint bearer-token decorator (T3.2).

Covers:
- default permissive posture (env unset → decorator is a no-op)
- 401 missing token when env is set
- 403 invalid token when env is set
- 200 on Authorization: Bearer match
- 200 on X-BOT003-Token match
"""

from __future__ import annotations

import pytest
from flask import Flask, jsonify

from bot003.dashboard._auth import require_write_token


def _make_app() -> Flask:
    app = Flask(__name__)

    @app.route("/api/test/write", methods=["POST"])
    @require_write_token
    def write():
        return jsonify({"status": "success"})

    return app


def test_no_token_configured_lets_request_through(monkeypatch):
    monkeypatch.delenv("BOT003_WRITE_TOKEN", raising=False)
    app = _make_app()
    with app.test_client() as c:
        r = c.post("/api/test/write")
    assert r.status_code == 200
    assert r.get_json() == {"status": "success"}


def test_token_configured_but_missing_returns_401(monkeypatch):
    monkeypatch.setenv("BOT003_WRITE_TOKEN", "deadbeef")
    app = _make_app()
    with app.test_client() as c:
        r = c.post("/api/test/write")
    assert r.status_code == 401
    body = r.get_json()
    assert body["status"] == "error"
    assert body["reason"] == "auth_required"


def test_token_configured_but_wrong_returns_403(monkeypatch):
    monkeypatch.setenv("BOT003_WRITE_TOKEN", "deadbeef")
    app = _make_app()
    with app.test_client() as c:
        r = c.post(
            "/api/test/write",
            headers={"Authorization": "Bearer wrongtoken"},
        )
    assert r.status_code == 403
    body = r.get_json()
    assert body["reason"] == "auth_invalid"


def test_bearer_token_match_succeeds(monkeypatch):
    monkeypatch.setenv("BOT003_WRITE_TOKEN", "deadbeef")
    app = _make_app()
    with app.test_client() as c:
        r = c.post(
            "/api/test/write",
            headers={"Authorization": "Bearer deadbeef"},
        )
    assert r.status_code == 200


def test_legacy_x_header_match_succeeds(monkeypatch):
    monkeypatch.setenv("BOT003_WRITE_TOKEN", "deadbeef")
    app = _make_app()
    with app.test_client() as c:
        r = c.post(
            "/api/test/write",
            headers={"X-BOT003-Token": "deadbeef"},
        )
    assert r.status_code == 200


def test_bearer_takes_precedence_over_legacy(monkeypatch):
    """If both headers are sent, Authorization (Bearer) wins.

    Documented contract — keeps the gate predictable when a client library
    auto-attaches both. The legacy header path is purely a curl convenience.
    """
    monkeypatch.setenv("BOT003_WRITE_TOKEN", "deadbeef")
    app = _make_app()
    with app.test_client() as c:
        r = c.post(
            "/api/test/write",
            headers={
                "Authorization": "Bearer wrongone",
                "X-BOT003-Token": "deadbeef",
            },
        )
    # Authorization is read first → wrong token → 403, even though the
    # legacy header was right.
    assert r.status_code == 403


@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_empty_token_env_is_treated_as_unset(monkeypatch, blank):
    """Whitespace-only ``BOT003_WRITE_TOKEN`` should disable enforcement.

    Otherwise a stray space in a `.env` file (e.g. ``BOT003_WRITE_TOKEN= ``)
    would create a half-enabled gate that's hard to debug — every request
    would 401 because the empty/blank "expected" string never matches a
    real client token.
    """
    monkeypatch.setenv("BOT003_WRITE_TOKEN", blank)
    app = _make_app()
    with app.test_client() as c:
        r = c.post("/api/test/write")
    assert r.status_code == 200
