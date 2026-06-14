"""ExportService — assemble issues + solutions + source-file references
into a format-agnostic ``ExportBundle`` consumed by docx / pdf / csv
exporters.

Why this lives in services/ and not in the route:
  - the same bundle feeds three formats; the route only picks the
    serializer.
  - reference-index allocation (the ``^[N]`` superscripts) needs a
    single pass that's easier to test in isolation than tangled with
    HTTP concerns.

Reference-index allocation rule:
  - Walk issues in scene order, then per issue walk its solutions.
  - For each row, take ``citations[].doc_id`` first (precise anchors),
    then ``source_doc_ids`` (file-level fallback).
  - First time a doc_id is encountered → assign next 1-based index.
  - Same doc cited from a later issue/solution reuses the same index.
  - Doc IDs that don't resolve to a Document or Attachment row in the
    scene get a placeholder ``[未知文档 <id 前 8 位>]`` filename so the
    bibliography can still surface them instead of silently dropping.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from bot050.api.errors import NotFoundError
from bot050.api.scene_guard import assert_scene_alive
from bot050.config import get_settings
from bot050.persistence.repositories.attachments import AttachmentsRepo
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.documents import DocumentsRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.repositories.solutions import SolutionsRepo
from bot050.persistence.types import IssueStatus, Severity

if TYPE_CHECKING:
    import duckdb

    from bot050.persistence.models import Citation


_SEVERITY_ZH: dict[str, str] = {
    Severity.CRITICAL.value: "最严重",
    Severity.HIGH.value: "严重",
    Severity.MEDIUM.value: "一般",
    Severity.LOW.value: "轻微",
}

_ISSUE_STATUS_ZH: dict[str, str] = {
    IssueStatus.OPEN.value: "未解决",
    IssueStatus.IN_PROGRESS.value: "推进中",
    IssueStatus.RESOLVED.value: "已落地",
}

# Solution.status is a free-form string defaulting to "proposed"; we
# translate the well-known values and pass anything unknown through
# so a future enum extension doesn't drop data.
_SOLUTION_STATUS_ZH: dict[str, str] = {
    "proposed": "拟采纳",
    "adopted": "已采纳",
    "rejected": "已驳回",
}

_SOURCE_REL_RE = re.compile(r"^Source relative path:\s*(.+?)\s*$", re.MULTILINE)


def _attachment_display_filename(storage_path: str, fallback: str) -> str:
    """Return the best human-readable source name for an attachment.

    Batch extraction uploads normalized text chunks, so the stored
    attachment filename can be a safe chunk name such as
    ``001_01_....docx.txt``. Those files carry a first-line
    ``Source relative path: <original>`` header; prefer that value so
    exports cite the real source document instead of the temporary
    upload artifact.
    """
    path = Path(get_settings().attachments_root) / storage_path
    try:
        prefix = path.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        return fallback
    match = _SOURCE_REL_RE.search(prefix)
    if not match:
        return fallback
    return match.group(1).strip() or fallback


@dataclass(frozen=True)
class RefEntry:
    index: int
    doc_id: str
    filename: str
    is_resolved: bool


@dataclass
class ExportSolution:
    id: str
    label: str
    description: str | None
    status: str
    status_zh: str
    ref_indices: list[int]
    source_filenames: list[str]


@dataclass
class ExportIssue:
    id: str
    label: str
    description: str | None
    severity: str
    severity_zh: str
    status: str
    status_zh: str
    ref_indices: list[int]
    source_filenames: list[str]
    solutions: list[ExportSolution]


@dataclass
class ExportBundle:
    scene_id: str
    scene_name: str
    generated_at: datetime
    issues: list[ExportIssue] = field(default_factory=list)
    references: list[RefEntry] = field(default_factory=list)


def severity_zh(value: str) -> str:
    return _SEVERITY_ZH.get(value, value)


def issue_status_zh(value: str) -> str:
    return _ISSUE_STATUS_ZH.get(value, value)


def solution_status_zh(value: str) -> str:
    return _SOLUTION_STATUS_ZH.get(value, value)


def build_export_bundle(
    conn: duckdb.DuckDBPyConnection,
    scene_id: str,
    *,
    issue_ids: list[str] | None = None,
) -> ExportBundle:
    """Assemble an export bundle for one scene.

    issue_ids: if not None, restrict to that subset (preserving
    request order). Unknown ids → 404 ISSUE_NOT_FOUND so callers can't
    silently miss data.
    """
    assert_scene_alive(conn, scene_id)
    try:
        scene = ScenesRepo(conn).get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc

    docs = DocumentsRepo(conn).list_by_scene(scene_id)
    atts = AttachmentsRepo(conn).list_by_scene(scene_id)
    filename_map: dict[str, str] = {}
    for d in docs:
        filename_map[d.id] = d.filename
    for a in atts:
        # Documents and attachments share the same id space at the
        # citation layer; collisions would be a data-integrity bug,
        # but if one happens we keep the document filename (more
        # likely the canonical reference target).
        filename_map.setdefault(
            a.id,
            _attachment_display_filename(a.storage_path, a.filename),
        )

    issues_repo = IssuesRepo(conn)
    sols_repo = SolutionsRepo(conn)
    raw_issues = issues_repo.list_by_scene(scene_id)
    by_id = {i.id: i for i in raw_issues}

    if issue_ids is not None:
        if not issue_ids:
            raise NotFoundError(
                "ISSUE_NOT_FOUND",
                "issue_ids filter is empty",
            )
        ordered = []
        missing: list[str] = []
        for iid in issue_ids:
            if iid in by_id:
                ordered.append(by_id[iid])
            else:
                missing.append(iid)
        if missing:
            raise NotFoundError(
                "ISSUE_NOT_FOUND",
                f"issues not found in scene {scene_id!r}: {missing}",
            )
        raw_issues = ordered

    references: list[RefEntry] = []
    ref_index_by_doc: dict[str, int] = {}

    def assign_ref(doc_id: str) -> int:
        existing = ref_index_by_doc.get(doc_id)
        if existing is not None:
            return existing
        idx = len(references) + 1
        filename = filename_map.get(doc_id)
        references.append(
            RefEntry(
                index=idx,
                doc_id=doc_id,
                filename=filename or f"[未知文档 {doc_id[:8]}]",
                is_resolved=filename is not None,
            )
        )
        ref_index_by_doc[doc_id] = idx
        return idx

    def collect_refs(
        source_doc_ids: list[str], citations: list[Citation]
    ) -> tuple[list[int], list[str]]:
        ordered_indices: list[int] = []
        seen_indices: set[int] = set()
        for c in citations:
            idx = assign_ref(c.doc_id)
            if idx not in seen_indices:
                ordered_indices.append(idx)
                seen_indices.add(idx)
        for did in source_doc_ids:
            idx = assign_ref(did)
            if idx not in seen_indices:
                ordered_indices.append(idx)
                seen_indices.add(idx)
        files = [references[i - 1].filename for i in ordered_indices]
        return ordered_indices, files

    issues_out: list[ExportIssue] = []
    for issue in raw_issues:
        i_refs, i_files = collect_refs(issue.source_doc_ids, issue.citations)
        sols_out: list[ExportSolution] = []
        for sol in sols_repo.list_by_issue(issue.id):
            s_refs, s_files = collect_refs(sol.source_doc_ids, sol.citations)
            sols_out.append(
                ExportSolution(
                    id=sol.id,
                    label=sol.label,
                    description=sol.description,
                    status=sol.status,
                    status_zh=solution_status_zh(sol.status),
                    ref_indices=s_refs,
                    source_filenames=s_files,
                )
            )
        issues_out.append(
            ExportIssue(
                id=issue.id,
                label=issue.label,
                description=issue.description,
                severity=issue.severity.value,
                severity_zh=severity_zh(issue.severity.value),
                status=issue.status.value,
                status_zh=issue_status_zh(issue.status.value),
                ref_indices=i_refs,
                source_filenames=i_files,
                solutions=sols_out,
            )
        )

    return ExportBundle(
        scene_id=scene_id,
        scene_name=scene.name,
        generated_at=datetime.now(tz=UTC),
        issues=issues_out,
        references=references,
    )
