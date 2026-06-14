"""Download filename helpers shared by binary/static export routes."""

from __future__ import annotations

import re
from urllib.parse import quote

_DOWNLOAD_UNSAFE_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def download_name(name: str, *, fallback: str = "scene") -> str:
    """Sanitize the display filename base while preserving UTF-8 text."""

    cleaned = _DOWNLOAD_UNSAFE_RE.sub("_", name).strip(" ._")
    return cleaned or fallback


def filename_safe(name: str) -> str:
    """ASCII-only value for the plain ``filename=`` header token."""

    return "".join(
        c if (c.isascii() and (c.isalnum() or c in "-_.")) else "_" for c in name
    )


def content_disposition_attachment(
    base_name: str,
    extension: str,
    *,
    fallback_id: str | None = None,
) -> str:
    """Build a browser-friendly Content-Disposition attachment value.

    ``filename`` remains ASCII for Starlette/header compatibility, while
    ``filename*`` carries the full UTF-8 scene/document name.
    """

    ext = extension.lstrip(".")
    display_base = download_name(base_name)
    ascii_base = filename_safe(display_base) or fallback_id or "download"
    filename_utf8 = quote(f"{display_base}.{ext}")
    return (
        f'attachment; filename="{ascii_base}.{ext}"; '
        f"filename*=UTF-8''{filename_utf8}"
    )
