"""Shared upload-size enforcement (Sec-2).

Every entry point that accepts a file upload — attachments,
documents/upload, scenes ingest, scenes ingest/stream — must call
`assert_payload_size(raw)` before persisting. The single helper keeps
the limit consistent and the error envelope identical.
"""

from __future__ import annotations

from bot050.api.errors import PayloadTooLargeError
from bot050.config import get_settings


def assert_payload_size(raw: bytes, *, label: str = "upload") -> None:
    limit = get_settings().max_upload_bytes
    if len(raw) > limit:
        raise PayloadTooLargeError(
            "PAYLOAD_TOO_LARGE",
            f"{label} is {len(raw)} bytes; max is {limit}",
            details={"size": len(raw), "limit": limit},
        )
