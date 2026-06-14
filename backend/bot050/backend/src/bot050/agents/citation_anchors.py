"""Source-text anchoring for local Codex extraction citations."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any, Literal

from bot050.agents.codex_contract import CodexExtractionResult
from bot050.agents.codex_fact_contract import CodexFactExtractionResult

EvidenceRole = Literal[
    "relation_evidence",
    "issue_problem_evidence",
    "solution_evidence",
    "fact_evidence",
    "mechanism_bridge",
]

_SOURCE_REL_RE = re.compile(r"^Source relative path:\s*(.+?)\s*$", re.MULTILINE)
_PAGE_RE = re.compile(r"^---\s*page\s+(\d+)\s*---\s*$", re.IGNORECASE)
_METADATA_PREFIXES = (
    "Source relative path:",
    "Source sha256:",
    "Chunk:",
    "Extracted text:",
)


class CitationAnchorError(ValueError):
    """Raised when a citation snippet cannot be anchored to source text."""


@dataclass(frozen=True)
class SourceAnchor:
    anchor_id: str
    doc_id: str
    filename: str
    source_path: str | None
    source_title: str | None
    page: int | None
    line_start: int
    line_end: int
    char_start: int
    char_end: int
    text: str
    quote_hash: str


def _line_offsets(text: str) -> list[int]:
    offsets: list[int] = []
    cursor = 0
    for line in text.splitlines(keepends=True):
        offsets.append(cursor)
        cursor += len(line)
    if not offsets and text:
        offsets.append(0)
    return offsets


def _parse_source_path(text: str) -> str | None:
    match = _SOURCE_REL_RE.search(text[:4096])
    if not match:
        return None
    return match.group(1).strip() or None


def _source_title(source_path: str | None, filename: str) -> str:
    if source_path:
        return PurePath(source_path).name
    return filename


def _anchor_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _anchor_id(doc_id: str, page: int | None, line_start: int, line_end: int) -> str:
    page_part = f"p{page:03d}" if page is not None else "p000"
    return f"{doc_id}#{page_part}-l{line_start:03d}-l{line_end:03d}"


def _is_metadata_or_blank(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    return any(stripped.startswith(prefix) for prefix in _METADATA_PREFIXES)


def _source_anchor_from_lines(
    *,
    current: list[tuple[int, str]],
    doc_id: str,
    filename: str,
    source_path: str | None,
    source_title: str,
    page: int | None,
    line_offsets: list[int],
    raw_lines: list[str],
) -> SourceAnchor | None:
    if not current:
        return None
    line_start = current[0][0]
    line_end = current[-1][0]
    char_start = line_offsets[line_start - 1]
    last_line = raw_lines[line_end - 1]
    char_end = line_offsets[line_end - 1] + len(last_line)
    anchor_text = "\n".join(line for _, line in current)
    if not anchor_text.strip():
        return None
    return SourceAnchor(
        anchor_id=_anchor_id(doc_id, page, line_start, line_end),
        doc_id=doc_id,
        filename=filename,
        source_path=source_path,
        source_title=source_title,
        page=page,
        line_start=line_start,
        line_end=line_end,
        char_start=char_start,
        char_end=char_end,
        text=anchor_text,
        quote_hash=_anchor_hash(anchor_text),
    )


def build_source_anchors(
    attachments: list[dict[str, Any]],
    *,
    max_lines_per_anchor: int = 8,
) -> list[SourceAnchor]:
    """Split injected attachment text into stable line/page anchors.

    The returned anchors use source line numbers from the injected text,
    not re-numbered content lines, so offsets stay debuggable against the
    exact prompt bundle and stored attachment text.
    """

    anchors: list[SourceAnchor] = []
    for attachment in attachments:
        doc_id = str(attachment["id"])
        filename = str(attachment.get("filename") or doc_id)
        text = str(attachment.get("text") or "")
        source_path = _parse_source_path(text)
        source_title = _source_title(source_path, filename)
        line_offsets = _line_offsets(text)
        raw_lines = text.splitlines()

        page: int | None = None
        current: list[tuple[int, str]] = []

        for idx, line in enumerate(raw_lines, start=1):
            page_match = _PAGE_RE.match(line.strip())
            if page_match:
                anchor = _source_anchor_from_lines(
                    current=current,
                    doc_id=doc_id,
                    filename=filename,
                    source_path=source_path,
                    source_title=source_title,
                    page=page,
                    line_offsets=line_offsets,
                    raw_lines=raw_lines,
                )
                if anchor is not None:
                    anchors.append(anchor)
                current.clear()
                page = int(page_match.group(1))
                continue
            if _is_metadata_or_blank(line):
                anchor = _source_anchor_from_lines(
                    current=current,
                    doc_id=doc_id,
                    filename=filename,
                    source_path=source_path,
                    source_title=source_title,
                    page=page,
                    line_offsets=line_offsets,
                    raw_lines=raw_lines,
                )
                if anchor is not None:
                    anchors.append(anchor)
                current.clear()
                continue
            current.append((idx, line))
            if len(current) >= max_lines_per_anchor:
                anchor = _source_anchor_from_lines(
                    current=current,
                    doc_id=doc_id,
                    filename=filename,
                    source_path=source_path,
                    source_title=source_title,
                    page=page,
                    line_offsets=line_offsets,
                    raw_lines=raw_lines,
                )
                if anchor is not None:
                    anchors.append(anchor)
                current.clear()
        anchor = _source_anchor_from_lines(
            current=current,
            doc_id=doc_id,
            filename=filename,
            source_path=source_path,
            source_title=source_title,
            page=page,
            line_offsets=line_offsets,
            raw_lines=raw_lines,
        )
        if anchor is not None:
            anchors.append(anchor)
        current.clear()
    return anchors


def _default_evidence_role(tool: str) -> EvidenceRole | None:
    if tool in {"add_relation", "update_relation"}:
        return "relation_evidence"
    if tool in {"add_issue", "update_issue"}:
        return "issue_problem_evidence"
    if tool in {"add_solution", "update_solution"}:
        return "solution_evidence"
    return None


def _default_fact_evidence_role(tool: str) -> EvidenceRole | None:
    if tool == "add_fact":
        return "fact_evidence"
    return None


def _find_anchor(citation: dict[str, Any], anchors: list[SourceAnchor]) -> tuple[SourceAnchor, int]:
    doc_id = str(citation.get("doc_id") or "")
    snippet = str(citation.get("snippet") or "").strip()
    anchor_id = citation.get("anchor_id")
    if not doc_id:
        raise CitationAnchorError("citation doc_id must not be empty")
    if not snippet:
        raise CitationAnchorError("citation snippet must not be empty")

    candidates = [anchor for anchor in anchors if anchor.doc_id == doc_id]
    if anchor_id:
        candidates = [anchor for anchor in candidates if anchor.anchor_id == anchor_id]
        if not candidates:
            raise CitationAnchorError(f"citation anchor_id {anchor_id!r} was not found")

    for anchor in candidates:
        local_offset = anchor.text.find(snippet)
        if local_offset >= 0:
            return anchor, local_offset
    raise CitationAnchorError(
        f"citation snippet was not found in source text for doc_id {doc_id!r}: {snippet[:80]!r}"
    )


def _anchored_citation(
    citation: dict[str, Any],
    *,
    anchors: list[SourceAnchor],
    evidence_role: EvidenceRole | None,
) -> dict[str, Any]:
    anchor, local_offset = _find_anchor(citation, anchors)
    snippet = str(citation.get("snippet") or "").strip()
    enriched = dict(citation)
    enriched.update(
        {
            "anchor_id": anchor.anchor_id,
            "source_title": anchor.source_title,
            "source_path": anchor.source_path,
            "page": anchor.page,
            "line_start": anchor.line_start,
            "line_end": anchor.line_end,
            "offset_start": anchor.char_start + local_offset,
            "offset_end": anchor.char_start + local_offset + len(snippet),
            "quote_hash": _anchor_hash(snippet),
        }
    )
    if evidence_role and not enriched.get("evidence_role"):
        enriched["evidence_role"] = evidence_role
    return enriched


def _validate_operation_citations(
    raw: dict[str, Any],
    anchors: list[SourceAnchor],
    *,
    role_for_tool: Callable[[str], EvidenceRole | None],
) -> dict[str, Any]:
    for operation in raw.get("operations") or []:
        tool = str(operation.get("tool") or "")
        input_payload = operation.get("input") or {}
        citations = input_payload.get("citations") or []
        role = role_for_tool(tool)
        if role and not citations:
            raise CitationAnchorError(f"{tool} requires anchored citations")
        if not citations:
            continue
        input_payload["citations"] = [
            _anchored_citation(citation, anchors=anchors, evidence_role=role)
            for citation in citations
        ]
    return raw


def validate_codex_result_citations(
    result: CodexExtractionResult,
    anchors: list[SourceAnchor],
) -> CodexExtractionResult:
    """Validate and enrich Codex graph operation citations before draft replay."""

    raw = _validate_operation_citations(
        result.model_dump(mode="json"),
        anchors,
        role_for_tool=_default_evidence_role,
    )
    return CodexExtractionResult.model_validate(raw)


def validate_codex_fact_result_citations(
    result: CodexFactExtractionResult,
    anchors: list[SourceAnchor],
) -> CodexFactExtractionResult:
    """Validate and enrich Codex fact operation citations before draft replay."""

    raw = _validate_operation_citations(
        result.model_dump(mode="json"),
        anchors,
        role_for_tool=_default_fact_evidence_role,
    )
    return CodexFactExtractionResult.model_validate(raw)
