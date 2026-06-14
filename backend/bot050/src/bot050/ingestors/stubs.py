from __future__ import annotations

import asyncio
import base64
from typing import TYPE_CHECKING

from bot050.ingestors.base import IngestedDocument, UnsupportedDocumentError, detect_language

if TYPE_CHECKING:
    from pathlib import Path

    from bot050.ingestors._qianfan_ocr import QianfanOcrClient


class OcrIngestor:
    """Image-document OCR via OpenRouter qianfan-ocr-fast (A3a).

    Stays in this file (was originally a stub) so the registration in
    `_INGESTORS` is byte-for-byte stable. When constructed without a
    client, behaves like the old MVP stub and raises
    `UnsupportedDocumentError` — this lets `select_ingestor` continue to
    expose the explicit "OCR not configured" path for unauthenticated
    deployments.
    """

    name = "ocr"

    def __init__(self, *, client: QianfanOcrClient | None = None) -> None:
        self._client = client

    def can_handle(self, filename: str, mime_type: str | None) -> bool:
        return (mime_type or "").lower().startswith("image/")

    def extract(self, path: Path, *, mime_type: str | None) -> IngestedDocument:
        if self._client is None:
            raise UnsupportedDocumentError(
                "OCR ingestor has no client configured; set BOT050_OPENROUTER_API_KEY"
            )
        return asyncio.run(self._extract_async(path))

    async def _extract_async(self, path: Path) -> IngestedDocument:
        # `self._client is None` is checked by caller; assert for type
        # narrowing in this private async helper.
        assert self._client is not None
        image_bytes = path.read_bytes()
        image_b64 = base64.b64encode(image_bytes).decode("ascii")
        text, conf = await self._client.recognize_image(image_b64)
        return IngestedDocument(
            text=text,
            ingestor_used=self.name,
            language=detect_language(text),
            ocr_used=True,
            ocr_confidence=conf,
        )


class AsrIngestor:
    name = "asr"

    def can_handle(self, filename: str, mime_type: str | None) -> bool:
        return (mime_type or "").lower().startswith("audio/")

    def extract(self, path: Path, *, mime_type: str | None) -> IngestedDocument:
        raise UnsupportedDocumentError("ASR ingestion is reserved for post-MVP audio documents")
