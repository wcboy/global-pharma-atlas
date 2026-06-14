from __future__ import annotations

from pathlib import Path

from docx import Document

from bot050.ingestors.base import IngestedDocument, detect_language


class DocxIngestor:
    name = "docx"

    def can_handle(self, filename: str, mime_type: str | None) -> bool:
        return (
            Path(filename).suffix.lower() == ".docx"
            or (mime_type or "").lower()
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )

    def extract(self, path: Path, *, mime_type: str | None) -> IngestedDocument:
        doc = Document(str(path))
        text = "\n".join(p.text for p in doc.paragraphs if p.text)
        return IngestedDocument(text=text, ingestor_used=self.name, language=detect_language(text))
