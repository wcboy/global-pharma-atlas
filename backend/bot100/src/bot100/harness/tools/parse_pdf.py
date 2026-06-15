"""ParsePdfTool — extract text/tables from PDF using pdfplumber."""
from __future__ import annotations

import os
from typing import Any

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool
from .config import ToolConfig


class ParsePdfTool(BaseTool):
    name = "parse_pdf"
    description = "Extract text and tables from PDF files using pdfplumber."
    input_schema = {
        "file_path": {"type": "string", "required": True},
    }

    def __init__(self, config: ToolConfig):
        self.config = config

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        file_path = payload.get("file_path")
        if not file_path or not os.path.exists(file_path):
            return ToolExecutionResult(
                tool_name=self.name, status="failed",
                error=f"File not found: {file_path}",
            )

        import pdfplumber

        output_dir = os.path.join(self.config.data_dir, "parsed")
        os.makedirs(output_dir, exist_ok=True)
        basename = os.path.splitext(os.path.basename(file_path))[0]

        text_parts = []
        tables_found = 0
        with pdfplumber.open(file_path) as pdf:
            for i, page in enumerate(pdf.pages):
                page_text = page.extract_text() or ""
                text_parts.append(f"--- Page {i+1} ---\n{page_text}")
                page_tables = page.extract_tables()
                if page_tables:
                    tables_found += len(page_tables)

        out_text = os.path.join(output_dir, f"{basename}.txt")
        with open(out_text, "w", encoding="utf-8") as f:
            f.write("\n\n".join(text_parts))

        return ToolExecutionResult(
            tool_name=self.name, status="success",
            output={
                "file": file_path,
                "output": out_text,
                "pages": len(text_parts),
                "tables_found": tables_found,
            },
        )
