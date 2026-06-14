"""Factory that turns Settings into a QianfanOcrClient (or None).

Lives in `ingestors/` rather than `_qianfan_ocr.py` so the client class
itself stays free of `Settings` imports (testable without env), and so
the lazy-load path used by `OcrIngestor` / `PdfOcrIngestor` has one
canonical entry point.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.ingestors._qianfan_ocr import QianfanOcrClient

if TYPE_CHECKING:
    from bot050.config import Settings


def qianfan_ocr_client_from_settings(settings: Settings) -> QianfanOcrClient | None:
    """Construct a QianfanOcrClient if Settings carries an OpenRouter
    API key, else None. Callers should treat None as "OCR not
    configured" — the OCR-aware ingestors fall back to their stub
    behaviour in that case."""

    if not settings.openrouter_api_key:
        return None
    return QianfanOcrClient(
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        model=settings.ocr_model,
    )
