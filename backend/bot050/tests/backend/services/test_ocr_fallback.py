"""Tests for the hybrid pdf_text → pdf_ocr fallback helper."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import fitz
import pytest

from bot050.config import Settings
from bot050.ingestors.base import IngestedDocument
from bot050.services._ocr_fallback import maybe_apply_ocr_fallback

if TYPE_CHECKING:
    from pathlib import Path


def _scanned_pdf(path: Path, pages: int = 5) -> Path:
    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page(width=72, height=72)
        page.draw_rect(fitz.Rect(10, 10, 60, 60), fill=(0.5, 0.5, 0.5))
    doc.save(path)
    doc.close()
    return path


def _settings_with_key() -> Settings:
    return Settings(
        openrouter_api_key="sk-test",
        ocr_fallback_chars_per_page=50,
    )


def _settings_without_key() -> Settings:
    return Settings(openrouter_api_key=None, ocr_fallback_chars_per_page=50)


@pytest.mark.asyncio
async def test_non_pdf_text_ingestor_skips_fallback(tmp_path: Path) -> None:
    extracted = IngestedDocument(text="markdown body", ingestor_used="markdown", language="en")
    result = await maybe_apply_ocr_fallback(
        extracted, file_path=tmp_path / "x.md", settings=_settings_with_key()
    )
    assert result is extracted  # unchanged identity


@pytest.mark.asyncio
async def test_rich_pdf_text_skips_fallback(tmp_path: Path) -> None:
    """5 pages * 200 chars >> 50 threshold — pdf_text was clearly enough."""

    pdf = _scanned_pdf(tmp_path / "rich.pdf", pages=5)
    extracted = IngestedDocument(text="x" * 1000, ingestor_used="pdf_text", language="zh-CN")
    result = await maybe_apply_ocr_fallback(extracted, file_path=pdf, settings=_settings_with_key())
    assert result is extracted


@pytest.mark.asyncio
async def test_sparse_pdf_text_without_key_skips_fallback(tmp_path: Path) -> None:
    pdf = _scanned_pdf(tmp_path / "sparse.pdf", pages=5)
    extracted = IngestedDocument(text="", ingestor_used="pdf_text", language=None)
    result = await maybe_apply_ocr_fallback(
        extracted, file_path=pdf, settings=_settings_without_key()
    )
    assert result is extracted


@pytest.mark.asyncio
async def test_sparse_pdf_text_with_key_triggers_fallback(tmp_path: Path) -> None:
    """3-page scan, pdf_text returns nothing → OCR runs and replaces text."""

    pdf = _scanned_pdf(tmp_path / "scan.pdf", pages=3)
    extracted = IngestedDocument(text="", ingestor_used="pdf_text", language=None)

    fake_client = AsyncMock()
    fake_client.recognize_image = AsyncMock(
        side_effect=[
            ("第一页", 0.9),
            ("第二页", 0.85),
            ("第三页", 0.8),
        ]
    )

    with patch(
        "bot050.services._ocr_fallback.qianfan_ocr_client_from_settings",
        return_value=fake_client,
    ):
        result = await maybe_apply_ocr_fallback(
            extracted, file_path=pdf, settings=_settings_with_key()
        )

    assert result is not extracted
    assert result.ingestor_used == "pdf_ocr_qianfan"
    assert result.ocr_used is True
    assert "第一页" in result.text
    assert "第三页" in result.text
    assert fake_client.recognize_image.call_count == 3


@pytest.mark.asyncio
async def test_threshold_boundary_below_triggers(tmp_path: Path) -> None:
    """5 pages × 49 chars = 245 chars → 49 chars/page (< 50) → fallback."""

    pdf = _scanned_pdf(tmp_path / "edge_below.pdf", pages=5)
    extracted = IngestedDocument(text="x" * 245, ingestor_used="pdf_text", language="zh-CN")

    fake_client = AsyncMock()
    fake_client.recognize_image = AsyncMock(return_value=("recovered", 0.9))

    with patch(
        "bot050.services._ocr_fallback.qianfan_ocr_client_from_settings",
        return_value=fake_client,
    ):
        result = await maybe_apply_ocr_fallback(
            extracted, file_path=pdf, settings=_settings_with_key()
        )

    assert result.ingestor_used == "pdf_ocr_qianfan"


@pytest.mark.asyncio
async def test_threshold_boundary_at_skips(tmp_path: Path) -> None:
    """5 pages × 50 chars = 250 chars → 50 chars/page (== 50) → keep."""

    pdf = _scanned_pdf(tmp_path / "edge_at.pdf", pages=5)
    extracted = IngestedDocument(text="x" * 250, ingestor_used="pdf_text", language="zh-CN")
    result = await maybe_apply_ocr_fallback(extracted, file_path=pdf, settings=_settings_with_key())
    assert result is extracted
