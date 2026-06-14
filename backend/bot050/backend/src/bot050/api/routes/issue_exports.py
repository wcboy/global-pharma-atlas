"""/api/issues/export — scene-scoped export of issues + solutions in
docx / pdf / csv formats.

Mounted as a separate router (instead of bolting onto ``issues.py``)
so the static path ``/api/issues/export`` cannot be shadowed by the
dynamic ``/api/issues/{issue_id}`` route. ``main.py`` registers this
router BEFORE the issues router for the same reason — FastAPI matches
in declaration order.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from bot050.api.dependencies import get_conn
from bot050.api.downloads import content_disposition_attachment
from bot050.services.export_service import build_export_bundle
from bot050.services.exporters.csv_exporter import render_csv
from bot050.services.exporters.docx_exporter import render_docx
from bot050.services.exporters.pdf_exporter import render_pdf

if TYPE_CHECKING:
    import duckdb


class ExportFormat(StrEnum):
    DOCX = "docx"
    PDF = "pdf"
    CSV = "csv"


_MEDIA_TYPE: dict[ExportFormat, str] = {
    ExportFormat.DOCX: (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ),
    ExportFormat.PDF: "application/pdf",
    ExportFormat.CSV: "text/csv; charset=utf-8",
}


router = APIRouter(prefix="/api/issues/export", tags=["issues"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


def _parse_issue_ids(raw: str | None) -> list[str] | None:
    """Accept either repeated query (?issue_ids=a&issue_ids=b) collapsed
    into one CSV string, or a single comma-separated value
    (?issue_ids=a,b,c). Whitespace tolerated, empty entries dropped.
    Returns None when the param is omitted, empty list when present
    but parses to nothing (treated as 404 by the service)."""
    if raw is None:
        return None
    parts = [p.strip() for p in raw.split(",")]
    return [p for p in parts if p]


@router.get("")
def export_issues(
    conn: ConnDep,
    scene_id: Annotated[str, Query(description="Scene to export")],
    format: Annotated[ExportFormat, Query(description="Export format")],
    issue_ids: Annotated[
        str | None,
        Query(
            description=(
                "Optional comma-separated subset of issue ids to export. "
                "Omit to export every alive issue in the scene."
            ),
        ),
    ] = None,
) -> Response:
    bundle = build_export_bundle(
        conn,
        scene_id,
        issue_ids=_parse_issue_ids(issue_ids),
    )

    if format == ExportFormat.DOCX:
        body = render_docx(bundle)
    elif format == ExportFormat.PDF:
        body = render_pdf(bundle)
    else:
        body = render_csv(bundle)

    return Response(
        content=body,
        media_type=_MEDIA_TYPE[format],
        headers={
            "Content-Disposition": content_disposition_attachment(
                bundle.scene_name,
                format.value,
                fallback_id=bundle.scene_id,
            ),
        },
    )
