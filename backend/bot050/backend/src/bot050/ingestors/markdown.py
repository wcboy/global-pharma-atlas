from __future__ import annotations

from pathlib import Path

from bot050.ingestors.base import IngestedDocument, detect_language


class MarkdownIngestor:
    name = "markdown"
    _extensions = {".md", ".markdown", ".txt"}
    _mime_types = {"text/markdown", "text/plain"}

    def can_handle(self, filename: str, mime_type: str | None) -> bool:
        suffix = Path(filename).suffix.lower()
        return suffix in self._extensions or (mime_type or "").lower() in self._mime_types

    def extract(self, path: Path, *, mime_type: str | None) -> IngestedDocument:
        text = path.read_text(encoding="utf-8")
        return IngestedDocument(
            text=text,
            ingestor_used=self.name,
            language=detect_language(text),
        )
