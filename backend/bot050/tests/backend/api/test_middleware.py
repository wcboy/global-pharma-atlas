"""Tests for the request_id middleware.

Every response carries an `X-Request-ID` header. If the inbound request
has one, it's echoed; otherwise the middleware generates a fresh ULID.
The id is also stashed on `request.state.request_id` so handlers (and
the error handler) can read it.
"""

from __future__ import annotations

from fastapi import FastAPI, Request

from bot050.api.middleware import RequestIDMiddleware


def _build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)

    @app.get("/echo")
    def echo(request: Request) -> dict[str, str]:
        return {"rid": request.state.request_id}

    return app


def test_response_carries_x_request_id_header() -> None:
    from fastapi.testclient import TestClient

    app = _build_app()
    with TestClient(app) as c:
        r = c.get("/echo")
        assert r.status_code == 200
        assert "x-request-id" in {k.lower() for k in r.headers}
        assert r.headers["x-request-id"] != ""


def test_inbound_request_id_is_echoed() -> None:
    from fastapi.testclient import TestClient

    app = _build_app()
    with TestClient(app) as c:
        r = c.get("/echo", headers={"X-Request-ID": "req_supplied"})
        assert r.headers["x-request-id"] == "req_supplied"
        assert r.json()["rid"] == "req_supplied"


def test_generated_request_id_is_a_string_of_useful_length() -> None:
    from fastapi.testclient import TestClient

    app = _build_app()
    with TestClient(app) as c:
        r = c.get("/echo")
        rid = r.headers["x-request-id"]
        assert isinstance(rid, str)
        assert len(rid) >= 16  # ULID stringification is 26 chars; allow slack


def test_two_requests_get_two_distinct_ids() -> None:
    from fastapi.testclient import TestClient

    app = _build_app()
    with TestClient(app) as c:
        r1 = c.get("/echo")
        r2 = c.get("/echo")
        assert r1.headers["x-request-id"] != r2.headers["x-request-id"]
