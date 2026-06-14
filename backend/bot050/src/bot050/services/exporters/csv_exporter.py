"""Render an ExportBundle to CSV.

Layout (one row per issue, dynamic solution columns):

    issue_id, severity_zh, status_zh,
    problem_label, problem_description, source_files,
    solution_1_label, solution_1_description, solution_1_status_zh,
    solution_2_label, solution_2_description, solution_2_status_zh,
    ...

``source_files`` is the union of files cited by the issue and all of
its solutions, semicolon-joined (per the user's spec: "封号隔开该条目
涉及到的所有文件原名称"). Order preserves first-cited order.

Description fields keep raw markdown — Excel will show literal ``$x^2$``
etc. CSV is structurally flat by design; the docx variant is the
rich-rendering one.
"""

from __future__ import annotations

import csv
import io
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bot050.services.export_service import ExportBundle, ExportIssue


_BASE_COLUMNS = (
    "issue_id",
    "severity_zh",
    "status_zh",
    "problem_label",
    "problem_description",
    "source_files",
)


def _row_source_files(issue: ExportIssue) -> str:
    seen: set[str] = set()
    ordered: list[str] = []
    for fname in issue.source_filenames:
        if fname not in seen:
            seen.add(fname)
            ordered.append(fname)
    for sol in issue.solutions:
        for fname in sol.source_filenames:
            if fname not in seen:
                seen.add(fname)
                ordered.append(fname)
    return ";".join(ordered)


def render_csv(bundle: ExportBundle) -> bytes:
    """Serialize bundle to CSV bytes (UTF-8 with BOM so Excel for
    Windows opens Chinese without garbling)."""
    max_solutions = max((len(i.solutions) for i in bundle.issues), default=0)

    headers = list(_BASE_COLUMNS)
    for k in range(1, max_solutions + 1):
        headers.extend(
            [
                f"solution_{k}_label",
                f"solution_{k}_description",
                f"solution_{k}_status_zh",
            ]
        )

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(headers)
    for issue in bundle.issues:
        row: list[str] = [
            issue.id,
            issue.severity_zh,
            issue.status_zh,
            issue.label,
            issue.description or "",
            _row_source_files(issue),
        ]
        for k in range(max_solutions):
            if k < len(issue.solutions):
                sol = issue.solutions[k]
                row.extend([sol.label, sol.description or "", sol.status_zh])
            else:
                row.extend(["", "", ""])
        writer.writerow(row)

    # UTF-8 BOM ("﻿") makes Excel-on-Windows auto-detect UTF-8;
    # other readers strip the BOM transparently.
    return ("﻿" + buf.getvalue()).encode("utf-8")
