from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock

import pytest

from bot050.ingestors import (
    AsrIngestor,
    DocxIngestor,
    MarkdownIngestor,
    OcrIngestor,
    PdfTextIngestor,
    UnsupportedDocumentError,
    select_ingestor,
)

if TYPE_CHECKING:
    from pathlib import Path


def test_markdown_ingestor_reads_utf8_text(tmp_path: Path) -> None:
    path = tmp_path / "policy.md"
    path.write_text("# 商保支付\n\nTPA 参与理赔审核。", encoding="utf-8")

    result = MarkdownIngestor().extract(path, mime_type="text/markdown")

    assert result.text == "# 商保支付\n\nTPA 参与理赔审核。"
    assert result.language == "zh-CN"
    assert result.ingestor_used == "markdown"


def test_docx_ingestor_reads_paragraph_text(tmp_path: Path) -> None:
    from docx import Document

    path = tmp_path / "interview.docx"
    doc = Document()
    doc.add_paragraph("第一段")
    doc.add_paragraph("第二段")
    doc.save(path)

    result = DocxIngestor().extract(path, mime_type=None)

    assert result.text == "第一段\n第二段"
    assert result.ingestor_used == "docx"


def test_pdf_text_ingestor_handles_blank_pdf(tmp_path: Path) -> None:
    from pypdf import PdfWriter

    path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with path.open("wb") as f:
        writer.write(f)

    result = PdfTextIngestor().extract(path, mime_type="application/pdf")

    assert result.text == ""
    assert result.ingestor_used == "pdf_text"


def test_ocr_without_client_remains_a_stub(tmp_path: Path) -> None:
    """When no QianfanOcrClient is injected (e.g. OPENROUTER_API_KEY not
    set), OcrIngestor falls back to the explicit-stub behaviour the
    earlier MVP shipped so unauthenticated deployments still get a
    clear UnsupportedDocumentError instead of an opaque AttributeError."""

    path = tmp_path / "scan.png"
    path.write_bytes(b"not-real-image")

    with pytest.raises(UnsupportedDocumentError, match="OCR"):
        OcrIngestor().extract(path, mime_type="image/png")


def test_asr_ingestor_is_explicit_stub(tmp_path: Path) -> None:
    path = tmp_path / "voice.mp3"
    path.write_bytes(b"not-real-audio")

    with pytest.raises(UnsupportedDocumentError, match="ASR"):
        AsrIngestor().extract(path, mime_type="audio/mpeg")


def test_ocr_with_client_calls_qianfan(tmp_path: Path) -> None:
    path = tmp_path / "scan.png"
    path.write_bytes(b"fake-png-bytes")

    client = AsyncMock()
    client.recognize_image = AsyncMock(return_value=("识别文字", 0.88))
    ingestor = OcrIngestor(client=client)

    result = ingestor.extract(path, mime_type="image/png")
    assert result.text == "识别文字"
    assert result.ingestor_used == "ocr"
    assert result.ocr_used is True
    assert result.ocr_confidence == 0.88
    assert client.recognize_image.call_count == 1


def test_select_ingestor_by_extension_and_mime_type() -> None:
    assert isinstance(select_ingestor("x.md", "text/markdown"), MarkdownIngestor)
    assert isinstance(select_ingestor("x.docx", None), DocxIngestor)
    assert isinstance(select_ingestor("x.bin", "application/pdf"), PdfTextIngestor)

    with pytest.raises(UnsupportedDocumentError):
        select_ingestor("x.xls", "application/vnd.ms-excel")


def test_select_ingestor_image_with_settings_attaches_client() -> None:
    """A3a: configured BOT050_OPENROUTER_API_KEY makes select_ingestor
    return an OcrIngestor with a client wired up — closing the gap that
    AUDIT.md flagged where the default registry returned the unconfigured
    stub even when settings had a key."""

    from bot050.config import Settings

    settings = Settings(openrouter_api_key="sk-test-key")
    ingestor = select_ingestor("photo.png", "image/png", settings=settings)
    assert isinstance(ingestor, OcrIngestor)
    assert ingestor._client is not None  # noqa: SLF001 — we own the test


def test_select_ingestor_image_without_api_key_returns_stub() -> None:
    """Symmetric: no API key → no client, raise path is preserved."""

    from bot050.config import Settings

    settings = Settings(openrouter_api_key=None)
    ingestor = select_ingestor("photo.png", "image/png", settings=settings)
    assert isinstance(ingestor, OcrIngestor)
    assert ingestor._client is None  # noqa: SLF001


def test_select_ingestor_image_without_settings_returns_stub() -> None:
    """Backward-compat: callers that don't pass settings still get the
    pre-A3a behavior."""

    ingestor = select_ingestor("photo.png", "image/png")
    assert isinstance(ingestor, OcrIngestor)
    assert ingestor._client is None  # noqa: SLF001
