from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.ingestors._qianfan_factory import qianfan_ocr_client_from_settings
from bot050.ingestors.base import DocumentIngestor, IngestedDocument, UnsupportedDocumentError
from bot050.ingestors.docx import DocxIngestor
from bot050.ingestors.markdown import MarkdownIngestor
from bot050.ingestors.pdf_ocr import PdfOcrIngestor
from bot050.ingestors.pdf_text import PdfTextIngestor
from bot050.ingestors.stubs import AsrIngestor, OcrIngestor

if TYPE_CHECKING:
    from bot050.config import Settings

_INGESTORS: tuple[DocumentIngestor, ...] = (
    MarkdownIngestor(),
    DocxIngestor(),
    PdfTextIngestor(),
    OcrIngestor(),
    AsrIngestor(),
)


def select_ingestor(
    filename: str,
    mime_type: str | None,
    *,
    settings: Settings | None = None,
) -> DocumentIngestor:
    """Pick the first ingestor that can handle the file.

    A3a — when ``settings`` is provided and the matched ingestor is the
    image-OCR one, lazily attach an OpenRouter qianfan client built from
    ``settings`` so that configured deployments get end-to-end image OCR
    without rewiring the registry. The factory returns ``None`` if no
    API key is set, in which case the unconfigured stub is returned and
    its ``extract`` raises ``UnsupportedDocumentError`` (preserving the
    explicit "OCR not configured" path).
    """
    for ingestor in _INGESTORS:
        if not ingestor.can_handle(filename, mime_type):
            continue
        if isinstance(ingestor, OcrIngestor) and settings is not None:
            client = qianfan_ocr_client_from_settings(settings)
            if client is not None:
                return OcrIngestor(client=client)
        return ingestor
    raise UnsupportedDocumentError(
        f"No document ingestor for {filename!r} ({mime_type or 'unknown'})"
    )


__all__ = [
    "AsrIngestor",
    "DocumentIngestor",
    "DocxIngestor",
    "IngestedDocument",
    "MarkdownIngestor",
    "OcrIngestor",
    "PdfOcrIngestor",
    "PdfTextIngestor",
    "UnsupportedDocumentError",
    "select_ingestor",
]
