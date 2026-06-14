"""Tests for PdfOcrIngestor — fallback ingestor that renders each PDF
page to PNG and ships it to QianfanOcrClient."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock

import fitz
import pytest

from bot050.ingestors.pdf_ocr import PdfOcrIngestor

if TYPE_CHECKING:
    from pathlib import Path


def _make_image_only_pdf(path: Path, pages: int = 2) -> None:
    """Build a PDF with no extractable text — only a gray rectangle per
    page. Mimics the scanned-document case where pdf_text returns empty."""

    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page(width=72, height=72)
        # draw a gray rectangle so the page is not blank-white but contains
        # no extractable text glyphs
        page.draw_rect(fitz.Rect(10, 10, 60, 60), color=(0.5, 0.5, 0.5), fill=(0.5, 0.5, 0.5))
    doc.save(path)
    doc.close()


@pytest.mark.asyncio
async def test_pdf_ocr_ingestor_renders_each_page_and_calls_client(tmp_path: Path) -> None:
    pdf = tmp_path / "scan.pdf"
    _make_image_only_pdf(pdf, pages=3)

    client = AsyncMock()
    # one return per page
    client.recognize_image = AsyncMock(
        side_effect=[
            ("第一页文字", 0.9),
            ("第二页文字", 0.8),
            ("第三页文字", 0.7),
        ]
    )
    ingestor = PdfOcrIngestor(client=client)

    result = await ingestor.extract_async(pdf, mime_type="application/pdf")

    assert client.recognize_image.call_count == 3
    assert result.text == "第一页文字\n\n第二页文字\n\n第三页文字"
    assert result.ingestor_used == "pdf_ocr_qianfan"
    assert result.ocr_used is True
    # average of 0.9, 0.8, 0.7
    assert result.ocr_confidence == pytest.approx(0.8, abs=0.01)


@pytest.mark.asyncio
async def test_pdf_ocr_ingestor_drops_empty_pages_from_average(tmp_path: Path) -> None:
    pdf = tmp_path / "scan_blank.pdf"
    _make_image_only_pdf(pdf, pages=2)

    client = AsyncMock()
    # second page returns empty text — should not contribute to confidence
    # average and should not appear in concatenated output
    client.recognize_image = AsyncMock(
        side_effect=[
            ("only page", 0.9),
            ("", 0.0),
        ]
    )
    ingestor = PdfOcrIngestor(client=client)

    result = await ingestor.extract_async(pdf, mime_type="application/pdf")

    assert result.text == "only page"
    assert result.ocr_confidence == pytest.approx(0.9, abs=0.01)


def test_pdf_ocr_ingestor_can_handle_pdf_extension() -> None:
    client = AsyncMock()
    ingestor = PdfOcrIngestor(client=client)
    assert ingestor.can_handle("scan.pdf", None) is True
    assert ingestor.can_handle("doc.pdf", "application/pdf") is True
    assert ingestor.can_handle("notes.txt", "text/plain") is False


def test_pdf_ocr_ingestor_extract_sync_runs_async_internally(tmp_path: Path) -> None:
    """The sync .extract() entry-point exists so ingestion_service can call
    PdfOcrIngestor through the same DocumentIngestor Protocol as pdf_text;
    it bridges to the async client via asyncio.run()."""

    pdf = tmp_path / "scan_sync.pdf"
    _make_image_only_pdf(pdf, pages=1)

    client = AsyncMock()
    client.recognize_image = AsyncMock(return_value=("sync entry", 0.85))
    ingestor = PdfOcrIngestor(client=client)

    result = ingestor.extract(pdf, mime_type="application/pdf")
    assert result.text == "sync entry"
    assert result.ocr_used is True
