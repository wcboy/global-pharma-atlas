from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader

from bot050.ingestors.base import IngestedDocument, detect_language


class PdfTextIngestor:
    name = "pdf_text"

    def can_handle(self, filename: str, mime_type: str | None) -> bool:
        return (
            Path(filename).suffix.lower() == ".pdf"
            or (mime_type or "").lower() == "application/pdf"
        )

    def extract(self, path: Path, *, mime_type: str | None) -> IngestedDocument:
        reader = PdfReader(path)
        page_text = [page.extract_text() or "" for page in reader.pages]
        text = "\n".join(part for part in page_text if part)
        return IngestedDocument(text=text, ingestor_used=self.name, language=detect_language(text))
