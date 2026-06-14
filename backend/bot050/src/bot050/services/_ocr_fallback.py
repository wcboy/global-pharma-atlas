"""Hybrid pdf_text → pdf_ocr fallback (A3a).

Lives outside `ingestion_service.py` so the threshold decision is a
pure function over (extracted, file_path, settings) — easy to test
without the IngestionService fixture mountain.

The fallback only fires when ALL of these are true:

1. The current `extracted` came from PdfTextIngestor (`ingestor_used
   == "pdf_text"`). Image OCR and richer text formats already chose
   their own ingestor.
2. `settings.openrouter_api_key` is set (otherwise OCR is disabled).
3. Average characters per PDF page is strictly below
   `settings.ocr_fallback_chars_per_page` (default 50). Equal-to is
   treated as "rich enough" — borderline rows keep their pdf_text
   extract instead of burning OCR quota.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import fitz

from bot050.ingestors._qianfan_factory import qianfan_ocr_client_from_settings
from bot050.ingestors.pdf_ocr import PdfOcrIngestor

if TYPE_CHECKING:
    from pathlib import Path

    from bot050.config import Settings
    from bot050.ingestors.base import IngestedDocument


async def maybe_apply_ocr_fallback(
    extracted: IngestedDocument,
    *,
    file_path: Path,
    settings: Settings,
) -> IngestedDocument:
    if extracted.ingestor_used != "pdf_text":
        return extracted
    if not settings.openrouter_api_key:
        return extracted

    page_count = _pdf_page_count(file_path)
    chars_per_page = len(extracted.text) / max(page_count, 1)
    if chars_per_page >= settings.ocr_fallback_chars_per_page:
        return extracted

    client = qianfan_ocr_client_from_settings(settings)
    if client is None:
        return extracted

    ocr = PdfOcrIngestor(client=client, page_dpi=settings.ocr_page_dpi)
    return await ocr.extract_async(file_path, mime_type="application/pdf")


def _pdf_page_count(path: Path) -> int:
    doc = fitz.open(path)
    try:
        return doc.page_count
    finally:
        doc.close()
