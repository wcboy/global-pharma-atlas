-- 0033: A3a OCR provenance on documents.
--
-- ocr_used flags rows whose text_extracted came from an OCR pipeline
-- (PdfOcrIngestor or OcrIngestor) rather than direct text extraction;
-- ocr_confidence is a 0..1 scalar averaged across pages, NULL when
-- the row was not OCR'd.
--
-- DuckDB note: ALTER TABLE ADD COLUMN does not yet support NOT NULL
-- constraints (`Adding columns with constraints not yet supported`).
-- The DEFAULT FALSE clause backfills existing rows with FALSE, so the
-- column is effectively non-null after this migration — Python writes
-- always set it explicitly (see DocumentsRepo.insert / update_extracted).

ALTER TABLE documents ADD COLUMN ocr_used BOOLEAN DEFAULT FALSE;
ALTER TABLE documents ADD COLUMN ocr_confidence DOUBLE;
