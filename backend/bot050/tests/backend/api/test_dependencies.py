"""Tests for FastAPI dependency callables: get_conn, get_request_id."""

from __future__ import annotations

from fastapi import Depends, FastAPI

from bot050.api.dependencies import get_conn, get_request_id
from bot050.api.middleware import RequestIDMiddleware


def test_get_conn_yields_per_request_cursor_and_closes_it() -> None:
    """`get_conn` yields a cursor derived from app.state.db.cursor() per
    request and closes it on teardown. Returning the shared connection
    directly is not thread-safe under FastAPI's sync-route threadpool;
    a fresh cursor per request is the documented DuckDB pattern.
    """
    from fastapi.testclient import TestClient

    class FakeCursor:
        def __init__(self) -> None:
            self.closed = False
            self.executed: list[str] = []

        def execute(self, sql: str) -> "FakeCursor":
            self.executed.append(sql)
            return self

        def close(self) -> None:
            self.closed = True

    class FakeConn:
        def __init__(self) -> None:
            self.cursors: list[FakeCursor] = []
            self.last: FakeCursor | None = None

        def cursor(self) -> FakeCursor:
            cur = FakeCursor()
            self.cursors.append(cur)
            self.last = cur
            return cur

    app = FastAPI()

    @app.get("/probe")
    def probe(conn: object = Depends(get_conn)) -> dict[str, bool]:
        return {"is_last_cursor": conn is app.state.db.last}

    fake = FakeConn()
    app.state.db = fake
    with TestClient(app) as c:
        r = c.get("/probe")
        assert r.json() == {"is_last_cursor": True}
    assert len(fake.cursors) == 2
    assert fake.cursors[0].executed == ["SELECT 1"]
    assert all(cur.closed for cur in fake.cursors)


def test_get_request_id_reads_from_request_state() -> None:
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.add_middleware(RequestIDMiddleware)

    @app.get("/who")
    def who(rid: str = Depends(get_request_id)) -> dict[str, str]:
        return {"rid": rid}

    with TestClient(app) as c:
        r = c.get("/who", headers={"X-Request-ID": "req_42"})
        assert r.json() == {"rid": "req_42"}


def test_get_request_id_falls_back_when_no_middleware() -> None:
    """If middleware is absent, get_request_id returns a placeholder so
    error handlers don't crash building ErrorResponse."""
    from fastapi.testclient import TestClient

    app = FastAPI()

    @app.get("/who")
    def who(rid: str = Depends(get_request_id)) -> dict[str, str]:
        return {"rid": rid}

    with TestClient(app) as c:
        r = c.get("/who")
        assert r.json()["rid"] == "unknown"
