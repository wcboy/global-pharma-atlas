"""Render an ExportBundle to PDF by converting the docx via LibreOffice.

Why "docx → soffice → pdf" rather than "md → pandoc+xelatex → pdf":
  - The user explicitly asked for docx-as-source-of-truth so the PDF
    matches the editable Word document byte-for-byte.
  - xelatex would need a TeX distribution; soffice ships pre-installed
    on most macOS / Linux distros our users care about.

We invoke ``soffice --headless`` as a subprocess. The binary name
varies (``soffice`` on macOS Homebrew, ``libreoffice`` on Debian);
both are probed.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from bot050.api.errors import ServiceUnavailableError
from bot050.services.exporters.docx_exporter import render_docx

if TYPE_CHECKING:
    from bot050.services.export_service import ExportBundle

_log = logging.getLogger(__name__)

_SOFFICE_TIMEOUT_S = 60
_SOFFICE_CANDIDATES = ("soffice", "libreoffice")


def _resolve_soffice() -> str:
    for name in _SOFFICE_CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    raise ServiceUnavailableError(
        "SOFFICE_UNAVAILABLE",
        "LibreOffice (soffice/libreoffice) not found on PATH; install LibreOffice "
        "to enable PDF export",
    )


def render_pdf(bundle: ExportBundle) -> bytes:
    """Convert ``bundle`` to PDF bytes via the docx pipeline. Raises
    ``ServiceUnavailableError`` when soffice is missing or fails."""
    soffice = _resolve_soffice()
    docx_bytes = render_docx(bundle)

    with tempfile.TemporaryDirectory(prefix="bot050-export-pdf-") as tmp:
        tmp_path = Path(tmp)
        docx_path = tmp_path / "source.docx"
        docx_path.write_bytes(docx_bytes)

        # soffice writes <stem>.pdf into --outdir. We use a fresh
        # outdir so glob is unambiguous.
        outdir = tmp_path / "out"
        outdir.mkdir()

        try:
            proc = subprocess.run(  # noqa: S603 — args are controlled
                [
                    soffice,
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(outdir),
                    str(docx_path),
                ],
                capture_output=True,
                timeout=_SOFFICE_TIMEOUT_S,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ServiceUnavailableError(
                "PDF_CONVERSION_TIMEOUT",
                f"soffice exceeded {_SOFFICE_TIMEOUT_S}s while converting docx to PDF",
            ) from exc

        if proc.returncode != 0:
            _log.error(
                "soffice failed (rc=%s) stdout=%r stderr=%r",
                proc.returncode,
                proc.stdout[:500],
                proc.stderr[:500],
            )
            raise ServiceUnavailableError(
                "PDF_CONVERSION_FAILED",
                f"soffice exited with code {proc.returncode}",
            )

        produced = list(outdir.glob("*.pdf"))
        if not produced:
            raise ServiceUnavailableError(
                "PDF_CONVERSION_FAILED",
                "soffice reported success but produced no PDF",
            )
        return produced[0].read_bytes()
