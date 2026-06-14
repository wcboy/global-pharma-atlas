"""PdfOcrIngestor — render each PDF page to PNG with pymupdf, ship the
image to QianfanOcrClient, concatenate recognized text.

Intentionally NOT registered in `_INGESTORS` in `ingestors/__init__.py`
— `select_ingestor` matches first-by-mime, so listing this ingestor
would route every PDF through OCR and burn API quota. Instead,
`ingestion_service` calls this ingestor explicitly when `pdf_text`
returns suspiciously thin output (see A3a hybrid fallback).
"""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path
from typing import TYPE_CHECKING

import fitz

from bot050.ingestors.base import IngestedDocument, detect_language

if TYPE_CHECKING:
    from bot050.ingestors._qianfan_ocr import QianfanOcrClient


class PdfOcrIngestor:
    name = "pdf_ocr_qianfan"

    def __init__(self, *, client: QianfanOcrClient, page_dpi: int = 200) -> None:
        self._client = client
        self._page_dpi = page_dpi

    def can_handle(self, filename: str, mime_type: str | None) -> bool:
        return (
            Path(filename).suffix.lower() == ".pdf"
            or (mime_type or "").lower() == "application/pdf"
        )

    def extract(self, path: Path, *, mime_type: str | None) -> IngestedDocument:
        return asyncio.run(self.extract_async(path, mime_type=mime_type))

    async def extract_async(self, path: Path, *, mime_type: str | None) -> IngestedDocument:
        page_texts: list[str] = []
        page_confs: list[float] = []
        doc = fitz.open(path)
        try:
            for page in doc:
                pix = page.get_pixmap(dpi=self._page_dpi)
                image_bytes = pix.tobytes("png")
                image_b64 = base64.b64encode(image_bytes).decode("ascii")
                text, conf = await self._client.recognize_image(image_b64)
                stripped = text.strip()
                if stripped:
                    page_texts.append(stripped)
                    page_confs.append(conf)
        finally:
            doc.close()

        full_text = "\n\n".join(page_texts)
        avg_conf: float | None = round(sum(page_confs) / len(page_confs), 3) if page_confs else None
        return IngestedDocument(
            text=full_text,
            ingestor_used=self.name,
            language=detect_language(full_text),
            ocr_used=True,
            ocr_confidence=avg_conf,
        )
