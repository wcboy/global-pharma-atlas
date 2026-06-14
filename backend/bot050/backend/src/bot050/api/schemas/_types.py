"""Shared field types for API schemas.

`UtcDatetime` — datetime serialized as ISO 8601 with `Z` suffix. DuckDB
returns naive datetimes for `TIMESTAMP` columns even when the producer
wrote a timezone-aware UTC moment. Without this, `pydantic` emits
`"2026-04-27T15:53:46"` (no offset), which `new Date(iso)` in the
browser interprets as **local** time — silently shifting every
recorded-at by the user's UTC offset. This serializer treats naive
datetimes as UTC and produces `"2026-04-27T15:53:46Z"`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from pydantic import PlainSerializer


def _serialize_as_utc_iso_z(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    else:
        value = value.astimezone(UTC)
    return value.isoformat().replace("+00:00", "Z")


UtcDatetime = Annotated[datetime, PlainSerializer(_serialize_as_utc_iso_z, return_type=str)]
