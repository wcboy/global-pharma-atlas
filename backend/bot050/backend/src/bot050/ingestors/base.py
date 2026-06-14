from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from pathlib import Path


class UnsupportedDocumentError(ValueError):
    """Raised when BOT050 has no MVP ingestor for a file type."""


@dataclass(frozen=True)
class IngestedDocument:
    text: str
    ingestor_used: str
    language: str | None = None
    # OCR provenance (A3a). `ocr_used=True` means the recognized text
    # came from an image-based OCR pipeline rather than direct text
    # extraction; `ocr_confidence` is a 0..1 scalar averaged across
    # pages (None for non-OCR ingestors). Downstream stores these on
    # Document so the citation viewer can flag OCR-derived passages.
    ocr_used: bool = False
    ocr_confidence: float | None = None


class DocumentIngestor(Protocol):
    name: str

    def can_handle(self, filename: str, mime_type: str | None) -> bool: ...

    def extract(self, path: Path, *, mime_type: str | None) -> IngestedDocument: ...


def detect_language(text: str) -> str | None:
    if not text:
        return None
    return "zh-CN" if any("\u4e00" <= char <= "\u9fff" for char in text) else "en"
