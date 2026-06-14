"""Document.ocr_used / ocr_confidence roundtrip + migration 0033."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Document
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.documents import DocumentsRepo

if TYPE_CHECKING:
    import duckdb


def _doc(*, ocr_used: bool = False, ocr_confidence: float | None = None) -> Document:
    return Document(
        id=new_id(),
        filename="scan.pdf",
        mime_type="application/pdf",
        ingestor_used="pdf_text",
        uploaded_at=now(),
        ocr_used=ocr_used,
        ocr_confidence=ocr_confidence,
    )


def test_document_default_ocr_fields(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = DocumentsRepo(migrated_conn)
    d = _doc()
    repo.insert(d)
    row = repo.get(d.id)
    assert row.ocr_used is False
    assert row.ocr_confidence is None


def test_document_ocr_fields_roundtrip(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = DocumentsRepo(migrated_conn)
    d = _doc(ocr_used=True, ocr_confidence=0.83)
    repo.insert(d)
    row = repo.get(d.id)
    assert row.ocr_used is True
    assert row.ocr_confidence == 0.83


def test_update_extracted_writes_ocr_fields(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = DocumentsRepo(migrated_conn)
    d = _doc()
    repo.insert(d)
    repo.update_extracted(
        d.id,
        text="OCR'd text",
        language="zh-CN",
        ingestor_used="pdf_ocr_qianfan",
        ocr_used=True,
        ocr_confidence=0.77,
    )
    row = repo.get(d.id)
    assert row.text_extracted == "OCR'd text"
    assert row.ingestor_used == "pdf_ocr_qianfan"
    assert row.ocr_used is True
    assert row.ocr_confidence == 0.77


def test_update_extracted_defaults_ocr_fields_to_false_none(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """Backwards-compat: callers that don't pass ocr_* kwargs get the
    pre-A3a behaviour (clear OCR provenance to False/None)."""

    repo = DocumentsRepo(migrated_conn)
    d = _doc(ocr_used=True, ocr_confidence=0.5)
    repo.insert(d)
    repo.update_extracted(
        d.id,
        text="reparsed",
        language="en",
        ingestor_used="pdf_text",
    )
    row = repo.get(d.id)
    assert row.ocr_used is False
    assert row.ocr_confidence is None
