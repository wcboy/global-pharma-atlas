"""Shared bearer-token gate for write-side dashboard endpoints (T3.2).

Default posture: **no token required**. The dashboard is built to run on
127.0.0.1 in a single-user dev loop, and the previous status quo was that
POST routes were openly callable from any local process. We don't break
that posture by default — that would force every existing dev workflow to
generate a token first.

Opt-in posture: set ``BOT003_WRITE_TOKEN`` in the environment (32-byte hex
generated with ``openssl rand -hex 32``). Once set, every endpoint
decorated with :func:`require_write_token` requires the same token to be
presented either as:

  - ``Authorization: Bearer <token>`` header (preferred, matches BOT050), or
  - ``X-BOT003-Token: <token>`` header (legacy convenience for curl/wget).

Failures:
  - missing token (when one is required): ``401 {"status":"error","reason":"auth_required"}``
  - wrong token: ``403 {"status":"error","reason":"auth_invalid"}``

Tokens are compared in constant time via :func:`hmac.compare_digest` so
timing oracles can't leak the secret bit-by-bit.

This module intentionally has zero side effects at import time and no
dependency on Flask app state, so unit tests can import it without booting
a request context.
"""

from __future__ import annotations

import functools
import hmac
import logging
import os
from collections.abc import Callable
from typing import Any, TypeVar

from flask import Response, jsonify, request

logger = logging.getLogger("bot003.dashboard")

_HEADER_BEARER = "Authorization"
_HEADER_LEGACY = "X-BOT003-Token"
_BEARER_PREFIX = "Bearer "

F = TypeVar("F", bound=Callable[..., Any])


def _extract_token() -> str | None:
    """Return the presented token, or None if neither header is set.

    Order: Authorization header wins over X-BOT003-Token. The bearer prefix
    is required on the Authorization header (no naked secret in that slot)
    to match RFC 6750 expectations.
    """
    bearer = request.headers.get(_HEADER_BEARER, "")
    if bearer.startswith(_BEARER_PREFIX):
        return bearer[len(_BEARER_PREFIX) :].strip() or None
    legacy = request.headers.get(_HEADER_LEGACY, "").strip()
    return legacy or None


def _get_expected_token() -> str | None:
    """Resolve the configured token; None means auth disabled.

    Read at *request time*, not import time, so tests can monkeypatch the
    env var and the next request picks it up immediately.

    Intentionally bypasses ``SETTINGS`` because the dashboard config object
    is loaded once at module import; we want the token to be cycleable via
    a Flask process restart, not require a re-import. (config.py's other
    env reads are similarly snapshotted; this is a deliberate exception so
    the security knob stays responsive.)
    """
    token = os.environ.get("BOT003_WRITE_TOKEN", "").strip()
    return token or None


def require_write_token(view: F) -> F:
    """Decorator: enforce bearer token on a Flask view, when configured.

    Behavior:
      - If ``BOT003_WRITE_TOKEN`` is unset/empty, the decorator is a no-op
        (default permissive posture documented above).
      - If the env var is set, the decorated view returns ``401`` for
        missing tokens and ``403`` for wrong tokens; only matching tokens
        reach the wrapped view.

    Used by:
      - :mod:`bot003.dashboard.routes.archive` :func:`pipeline_trigger`
      - :mod:`bot003.dashboard.routes.pricing` :func:`export_cross_country`

    The decorator is intentionally minimal (no role/scope distinction) —
    BOT003's dashboard has a single sensitive surface (writes), and a
    shared secret is enough for the single-user local dev model. If the
    threat model ever expands to multi-user, swap this for the BOT050 JWT
    middleware.
    """

    @functools.wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Response:
        expected = _get_expected_token()
        if expected is None:
            # Auth disabled — match historical behaviour.
            return view(*args, **kwargs)

        presented = _extract_token()
        if not presented:
            logger.warning(
                "write-token: missing on %s %s (peer=%s)",
                request.method,
                request.path,
                request.remote_addr,
            )
            return (
                jsonify(
                    {
                        "status": "error",
                        "reason": "auth_required",
                        "message": (
                            "BOT003_WRITE_TOKEN is enforced — present a token via "
                            "Authorization: Bearer <token> or X-BOT003-Token header."
                        ),
                    }
                ),
                401,
            )

        if not hmac.compare_digest(presented, expected):
            logger.warning(
                "write-token: invalid on %s %s (peer=%s)",
                request.method,
                request.path,
                request.remote_addr,
            )
            return (
                jsonify(
                    {
                        "status": "error",
                        "reason": "auth_invalid",
                        "message": "Token does not match BOT003_WRITE_TOKEN.",
                    }
                ),
                403,
            )

        return view(*args, **kwargs)

    return wrapped  # type: ignore[return-value]


__all__ = ["require_write_token"]
