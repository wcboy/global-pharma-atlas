"""ASGI middleware that tags every request with a unique id.

`request.state.request_id` is set before the handler runs, and the
`X-Request-ID` response header is set on the way out. If the client
supplied its own header, we echo it instead of generating a new one —
that makes log correlation across services work.

Implemented as a pure-ASGI middleware (not Starlette `BaseHTTPMiddleware`)
because the latter swallows the response path when downstream raises an
exception that is converted by FastAPI's registered `Exception` handler:
the middleware's `call_next` re-raises and never reaches the post-call
header-injection step. A pure-ASGI implementation wraps `send` directly,
so the `X-Request-ID` header is attached at the point the
`http.response.start` event flows out — independent of whether the
response was produced by a route or by an exception handler.

Note: Starlette routes ``Exception`` (and 500-status) handlers to
``ServerErrorMiddleware``, which sits OUTSIDE this middleware. The
``Exception`` fallback handler in `main.py` therefore stamps the
``X-Request-ID`` header directly on its returned response so that
500-class responses still carry the id even though they bypass this
middleware on the way out.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request

from bot050.persistence.ids import new_id

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Receive, Scope, Send


HEADER_NAME = b"x-request-id"
HEADER_NAME_STR = "X-Request-ID"


class RequestIDMiddleware:
    """Pure-ASGI middleware that stamps every response with X-Request-ID.

    Pure-ASGI is required (rather than `BaseHTTPMiddleware`) so the
    header is added even on responses produced by FastAPI's `Exception`
    fallback handler, where `BaseHTTPMiddleware.call_next` would re-raise
    and skip the header-injection step.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Read the inbound id (case-insensitive) or mint a fresh one.
        rid = _read_inbound_request_id(scope) or new_id()

        # Stash on request.state so handlers + dependencies can read it.
        # request.state is backed by scope['state'], so any later
        # ``Request(scope)`` (e.g. one constructed by ServerErrorMiddleware
        # before invoking the Exception handler) sees the same value.
        request = Request(scope, receive=receive)
        request.state.request_id = rid

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                # Drop any existing X-Request-ID header to avoid
                # duplicates, then add ours.
                headers = [(k, v) for (k, v) in message.get("headers", []) if k != HEADER_NAME]
                headers.append((HEADER_NAME, rid.encode("latin-1")))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_header)


def _read_inbound_request_id(scope: Scope) -> str | None:
    for key, value in scope.get("headers", []):
        if key == HEADER_NAME:
            try:
                decoded: str = value.decode("latin-1")
            except UnicodeDecodeError:
                return None
            return decoded
    return None
