"""JWT access tokens for multi-user sessions."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt


def mint_access_token(*, user_id: str, secret: str, days: int = 7) -> str:
    now = datetime.now(tz=UTC)
    payload: dict[str, Any] = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=days)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def parse_user_id(token: str, *, secret: str) -> str | None:
    try:
        payload = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.InvalidTokenError:
        return None
    sub = payload.get("sub")
    return str(sub) if sub else None
