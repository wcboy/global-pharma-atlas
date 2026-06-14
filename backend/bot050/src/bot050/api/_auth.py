"""Optional auth on /api/* — JWT (multi-user) or static bearer (legacy).

When ``BOT050_JWT_SECRET`` is set, every ``/api/*`` request except the
exempt list must carry ``Authorization: Bearer <jwt>`` minted by
``POST /api/auth/login``. ``request.state.user_id`` is set for routes.

When JWT is unset but ``BOT050_API_TOKEN`` is set, the previous static
bearer gate applies unchanged.

When both are unset, /api/* is open (local single-user dev).

Implemented as pure-ASGI middleware (see RequestIDMiddleware rationale
in ``middleware.py``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request

from bot050.api.middleware import HEADER_NAME_STR
from bot050.api.schemas.common import ErrorResponse
from bot050.auth.jwt_tokens import parse_user_id
from bot050.persistence.ids import new_id

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Receive, Scope, Send

_BEARER_PREFIX = "bearer "

# Paths that must work without a prior login (CORS preflight is handled
# separately via the HTTP method gate below).
_AUTH_EXEMPT_PATHS: frozenset[str] = frozenset(
    {
        "/api/health",
        "/api/auth/status",
        "/api/auth/register",
        "/api/auth/login",
    }
)


def read_bearer_token_from_scope(scope: Scope) -> str | None:
    for key, value in scope.get("headers", []):
        if key == b"authorization":
            try:
                decoded = value.decode("latin-1")
            except UnicodeDecodeError:
                return None
            if decoded.lower().startswith(_BEARER_PREFIX):
                return decoded[len(_BEARER_PREFIX) :].strip()
            return None
    return None


class ApiAuthMiddleware:
    """Gate /api/* on JWT and/or a static bearer token."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        jwt_secret: str | None,
        expected_token: str | None,
    ) -> None:
        self.app = app
        self.jwt_secret = jwt_secret
        self.expected_token = expected_token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if scope.get("method", "").upper() == "OPTIONS":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        if not path.startswith("/api/"):
            await self.app(scope, receive, send)
            return

        if path == "/api/health":
            await self.app(scope, receive, send)
            return

        if path in _AUTH_EXEMPT_PATHS:
            await self.app(scope, receive, send)
            return

        if self.jwt_secret:
            provided = read_bearer_token_from_scope(scope)
            if provided is None:
                await _send_unauthorized(scope, send)
                return
            uid = parse_user_id(provided, secret=self.jwt_secret)
            if uid is None:
                await _send_unauthorized(scope, send)
                return
            request = Request(scope, receive=receive)
            request.state.user_id = uid
            await self.app(scope, receive, send)
            return

        if self.expected_token is not None:
            provided = read_bearer_token_from_scope(scope)
            if provided is None or provided != self.expected_token:
                await _send_unauthorized(scope, send)
                return

        await self.app(scope, receive, send)


async def _send_unauthorized(scope: Scope, send: Send) -> None:
    rid = _request_id_from_scope(scope) or new_id()
    body = (
        ErrorResponse(
            error_code="UNAUTHORIZED",
            message="missing or invalid bearer token",
            details={},
            request_id=rid,
        )
        .model_dump_json()
        .encode("utf-8")
    )
    await send(
        {
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json"),
                (HEADER_NAME_STR.lower().encode("latin-1"), rid.encode("latin-1")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def _request_id_from_scope(scope: Scope) -> str | None:
    state = scope.get("state")
    if isinstance(state, dict):
        rid = state.get("request_id")
        if isinstance(rid, str):
            return rid
    return None


# Backwards-compatible alias for tests/docs that still say "BearerToken".
BearerTokenMiddleware = ApiAuthMiddleware
