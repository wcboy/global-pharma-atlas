#!/usr/bin/env python3
"""Batch-load commercial insurance policy materials into BOT050 Policy Graph.

This is intentionally an operational harness, not a reusable product path:
it normalizes local source files to text attachments, calls the running BOT050
Codex extraction SSE route, commits each successful batch, and writes an
auditable manifest/progress log under the thesis evidence inbox.
"""

from __future__ import annotations

import argparse
import hashlib
import html.parser
import json
import mimetypes
import os
import re
import subprocess
import sys
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime
from email import policy
from email.parser import BytesParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import httpx
from docx import Document
from pypdf import PdfReader

SOURCE_ROOT = Path(os.environ.get("CHI_POLICY_SOURCE_ROOT", "data/source_materials"))
EVIDENCE_DIR = Path(os.environ.get("EVIDENCE_INBOX_DIR", "data/evidence_inbox"))
DEFAULT_BASE_URL = "http://127.0.0.1:8050"
DEFAULT_SCENE_ID = "01KR60R1PCSE9RT1KHZ540Z8SV"
DEFAULT_TOPIC = "商业健康险创新药目录落地机制"
EXTRACTION_KINDS = {"graph", "facts"}

INCLUDED_XLSX = {
    "会议/访谈对象.xlsx",
    "会议/拟邀请专家名单-高亮.xlsx",
    "会议/1012会议/加保司-拟邀请专家名单-251011.xlsx",
}
INCLUDED_PDFS = {
    "a32f9f2f3fc046afaf08471f87456ce3.pdf",
    "da298734646c4a4ca1b5ca612ee23fb1.pdf",
    "会议/0425 “加强商保和医保有效衔接，支持创新药械发展会议”.pdf",
    "访谈/2-250701专家访谈问卷.pdf",
}
INCLUDED_EXTS = {".docx", ".doc", ".wps", ".txt", ".md", ".markdown", ".html", ".mhtml", ".pptx"}
EXCLUDED_EXTS = {".zip", ".jpg", ".jpeg", ".png", ".m4a"}
CHUNK_CHARS = 55_000
CHUNK_OVERLAP = 1_000


class _HTMLTextExtractor(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"} and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        text = data.strip()
        if text:
            self.parts.append(text)

    def text(self) -> str:
        return "\n".join(self.parts)


@dataclass
class SourceItem:
    index: int
    relative_path: str
    absolute_path: str
    extension: str
    size_bytes: int
    sha256: str
    included: bool
    reason: str
    extracted_chars: int = 0
    chunk_count: int = 0
    extraction_error: str | None = None


@dataclass
class AttachmentChunk:
    source_index: int
    relative_path: str
    chunk_index: int
    chunk_count: int
    text_path: str
    text_sha256: str
    char_count: int
    attachment_id: str | None = None
    attachment_filename: str | None = None
    batch_index: int | None = None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _read_docx(path: Path) -> str:
    doc = Document(str(path))
    parts: list[str] = []
    for paragraph in doc.paragraphs:
        if paragraph.text.strip():
            parts.append(paragraph.text.strip())
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append("\t".join(cells))
    return "\n".join(parts)


def _read_pdf(path: Path) -> str:
    reader = PdfReader(str(path))
    parts: list[str] = []
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text.strip():
            parts.append(f"--- page {i} ---\n{text.strip()}")
    return "\n\n".join(parts)


def _read_pdf_with_text_fallback(path: Path) -> str:
    try:
        return _read_pdf(path)
    except Exception:
        raw = path.read_bytes()
        if not raw.lstrip().startswith(b"<"):
            raise
        text = _read_text(path)
        parser = _HTMLTextExtractor()
        parser.feed(text)
        parsed = parser.text()
        return parsed if parsed.strip() else text


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _decode_mime_text_part(part: Any) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        raw_payload = part.get_payload()
        if isinstance(raw_payload, str):
            payload = raw_payload.encode("utf-8", errors="replace")
        else:
            payload = b""

    candidates: list[str] = []
    if part.get_content_charset():
        candidates.append(part.get_content_charset() or "")
    ascii_preview = payload[:5000].decode("ascii", errors="ignore")
    match = re.search(r"charset\s*=\s*['\"]?([A-Za-z0-9._-]+)", ascii_preview, flags=re.I)
    if match:
        candidates.append(match.group(1))
    candidates.extend(["utf-8", "utf-8-sig", "gb18030", "gbk"])

    seen: set[str] = set()
    for encoding in candidates:
        normalized = encoding.lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        try:
            return payload.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return payload.decode("utf-8", errors="replace")


def _read_mhtml(path: Path) -> str:
    message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    html_parts: list[str] = []
    text_parts: list[str] = []
    parts = message.walk() if message.is_multipart() else [message]
    for part in parts:
        if part.is_multipart():
            continue
        if part.get_content_disposition() == "attachment":
            continue
        content_type = part.get_content_type()
        if content_type not in {"text/html", "text/plain"}:
            continue
        content = _decode_mime_text_part(part)
        if not content.strip():
            continue
        if content_type == "text/html":
            parser = _HTMLTextExtractor()
            parser.feed(content)
            parsed = parser.text()
            if parsed.strip():
                html_parts.append(parsed)
        else:
            text_parts.append(content)
    text = "\n\n".join(html_parts or text_parts)
    if text.strip():
        return text

    raw = _read_text(path)
    parser = _HTMLTextExtractor()
    parser.feed(raw)
    fallback = parser.text()
    return fallback if fallback.strip() else raw


def _read_pptx(path: Path) -> str:
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    slides: list[tuple[int, str]] = []
    with zipfile.ZipFile(path) as zf:
        names = sorted(
            (n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
            key=lambda n: int(re.search(r"slide(\d+)\.xml", n).group(1)),
        )
        for name in names:
            root = ET.fromstring(zf.read(name))
            texts = [el.text.strip() for el in root.findall(".//a:t", ns) if el.text and el.text.strip()]
            if texts:
                idx = int(re.search(r"slide(\d+)\.xml", name).group(1))
                slides.append((idx, "\n".join(texts)))
    return "\n\n".join(f"--- slide {idx} ---\n{text}" for idx, text in slides)


def _read_xlsx(path: Path) -> str:
    ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall(".//main:si", ns):
                texts = [t.text or "" for t in si.findall(".//main:t", ns)]
                shared.append("".join(texts).strip())

        rows: list[str] = []
        sheet_names = sorted(
            (n for n in zf.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
            key=lambda n: int(re.search(r"sheet(\d+)\.xml", n).group(1)),
        )
        for sheet_name in sheet_names:
            sheet_idx = int(re.search(r"sheet(\d+)\.xml", sheet_name).group(1))
            root = ET.fromstring(zf.read(sheet_name))
            rows.append(f"--- sheet {sheet_idx} ---")
            for row in root.findall(".//main:row", ns):
                cells: list[str] = []
                for c in row.findall("main:c", ns):
                    value = c.find("main:v", ns)
                    if value is None or value.text is None:
                        continue
                    cell_type = c.attrib.get("t")
                    text = value.text
                    if cell_type == "s":
                        try:
                            text = shared[int(value.text)]
                        except (ValueError, IndexError):
                            text = value.text
                    if text.strip():
                        cells.append(text.strip())
                if cells:
                    rows.append("\t".join(cells))
    return "\n".join(rows)


def _read_with_textutil(path: Path) -> str:
    proc = subprocess.run(
        ["textutil", "-convert", "txt", "-stdout", str(path)],
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace") or "textutil failed")
    return proc.stdout.decode("utf-8", errors="replace")


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return _normalize_text(_read_docx(path))
    if suffix == ".pdf":
        return _normalize_text(_read_pdf_with_text_fallback(path))
    if suffix in {".txt", ".md", ".markdown"}:
        return _normalize_text(_read_text(path))
    if suffix == ".html":
        parser = _HTMLTextExtractor()
        parser.feed(_read_text(path))
        parsed = parser.text()
        return _normalize_text(parsed if parsed.strip() else _read_text(path))
    if suffix == ".mhtml":
        return _normalize_text(_read_mhtml(path))
    if suffix == ".pptx":
        return _normalize_text(_read_pptx(path))
    if suffix == ".xlsx":
        return _normalize_text(_read_xlsx(path))
    if suffix in {".doc", ".wps"}:
        return _normalize_text(_read_with_textutil(path))
    raise ValueError(f"unsupported extension {suffix}")


def classify(
    path: Path,
    source_root: Path,
    *,
    include_all_text: bool = False,
    exclude_substrings: list[str] | None = None,
) -> tuple[bool, str]:
    rel = path.relative_to(source_root).as_posix()
    suffix = path.suffix.lower()
    for needle in exclude_substrings or []:
        if needle and needle in rel:
            return False, f"excluded by substring {needle!r}"
    if path.name == ".DS_Store":
        return False, "hidden .DS_Store"
    if suffix in EXCLUDED_EXTS:
        return False, f"excluded non-text extension {suffix}"
    if "/报销/" in rel:
        return False, "reimbursement artifact"
    if suffix == ".pdf":
        if include_all_text:
            return True, "included source pdf"
        if "/政策原文下载/" in rel:
            return True, "included source pdf"
        return (rel in INCLUDED_PDFS, "included source pdf" if rel in INCLUDED_PDFS else "excluded receipt/non-source pdf")
    if suffix == ".xlsx":
        if include_all_text:
            return True, "included source spreadsheet"
        return (rel in INCLUDED_XLSX, "included expert/source spreadsheet" if rel in INCLUDED_XLSX else "excluded logistics spreadsheet")
    if suffix in INCLUDED_EXTS:
        return True, f"included {suffix}"
    return False, f"unsupported extension {suffix or '<none>'}"


def build_manifest(
    source_root: Path,
    *,
    include_all_text: bool = False,
    exclude_substrings: list[str] | None = None,
) -> list[SourceItem]:
    files = sorted(p for p in source_root.rglob("*") if p.is_file())
    items: list[SourceItem] = []
    for index, path in enumerate(files, start=1):
        included, reason = classify(
            path,
            source_root,
            include_all_text=include_all_text,
            exclude_substrings=exclude_substrings,
        )
        items.append(
            SourceItem(
                index=index,
                relative_path=path.relative_to(source_root).as_posix(),
                absolute_path=str(path),
                extension=path.suffix.lower() or "<none>",
                size_bytes=path.stat().st_size,
                sha256=_sha256(path),
                included=included,
                reason=reason,
            )
        )
    return items


def filter_source_items(
    items: list[SourceItem], min_source_index: int | None, max_source_index: int | None
) -> list[SourceItem]:
    selected: list[SourceItem] = []
    for item in items:
        if min_source_index is not None and item.index < min_source_index:
            continue
        if max_source_index is not None and item.index > max_source_index:
            continue
        selected.append(item)
    return selected


def write_prepared_texts(items: list[SourceItem], run_dir: Path) -> list[AttachmentChunk]:
    text_dir = run_dir / "texts"
    text_dir.mkdir(parents=True, exist_ok=True)
    chunks: list[AttachmentChunk] = []
    for item in items:
        if not item.included:
            continue
        path = Path(item.absolute_path)
        try:
            text = extract_text(path)
            if not text:
                raise ValueError("no extractable text")
        except Exception as exc:
            item.extraction_error = f"{type(exc).__name__}: {exc}"
            continue

        item.extracted_chars = len(text)
        text_parts: list[str] = []
        if len(text) <= CHUNK_CHARS:
            text_parts = [text]
        else:
            start = 0
            while start < len(text):
                end = min(len(text), start + CHUNK_CHARS)
                text_parts.append(text[start:end])
                if end == len(text):
                    break
                start = max(0, end - CHUNK_OVERLAP)
        item.chunk_count = len(text_parts)

        for chunk_index, body in enumerate(text_parts, start=1):
            header = "\n".join(
                [
                    f"Source relative path: {item.relative_path}",
                    f"Source sha256: {item.sha256}",
                    f"Chunk: {chunk_index}/{len(text_parts)}",
                    "",
                    "Extracted text:",
                    "",
                ]
            )
            payload = header + body
            safe_name = re.sub(r"[^0-9A-Za-z._-]+", "_", item.relative_path)
            if len(safe_name) > 160:
                safe_name = safe_name[-160:]
            out = text_dir / f"{item.index:03d}_{chunk_index:02d}_{safe_name}.txt"
            out.write_text(payload, encoding="utf-8")
            chunks.append(
                AttachmentChunk(
                    source_index=item.index,
                    relative_path=item.relative_path,
                    chunk_index=chunk_index,
                    chunk_count=len(text_parts),
                    text_path=str(out),
                    text_sha256=hashlib.sha256(payload.encode("utf-8")).hexdigest(),
                    char_count=len(payload),
                    attachment_filename=out.name,
                )
            )
    return chunks


def make_batches(
    chunks: list[AttachmentChunk],
    *,
    max_chars: int,
    max_attachments: int,
    batch_mode: str,
) -> list[list[AttachmentChunk]]:
    if batch_mode == "source-file":
        batches_by_source: dict[int, list[AttachmentChunk]] = {}
        for chunk in chunks:
            batches_by_source.setdefault(chunk.source_index, []).append(chunk)
        batches = [batches_by_source[idx] for idx in sorted(batches_by_source)]
        for batch_index, batch in enumerate(batches, start=1):
            for chunk in batch:
                chunk.batch_index = batch_index
        return batches

    batches: list[list[AttachmentChunk]] = []
    current: list[AttachmentChunk] = []
    current_chars = 0
    for chunk in chunks:
        would_exceed = (
            current
            and (current_chars + chunk.char_count > max_chars or len(current) >= max_attachments)
        )
        if would_exceed:
            batches.append(current)
            current = []
            current_chars = 0
        current.append(chunk)
        current_chars += chunk.char_count
    if current:
        batches.append(current)
    for batch_index, batch in enumerate(batches, start=1):
        for chunk in batch:
            chunk.batch_index = batch_index
    return batches


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def upload_attachment(client: httpx.Client, base_url: str, scene_id: str, chunk: AttachmentChunk) -> str:
    path = Path(chunk.text_path)
    mime = mimetypes.guess_type(path.name)[0] or "text/plain"
    with path.open("rb") as f:
        response = client.post(
            f"{base_url}/api/scenes/{scene_id}/attachments",
            files={"file": (chunk.attachment_filename or path.name, f, mime)},
            timeout=120,
        )
    response.raise_for_status()
    data = response.json()
    chunk.attachment_id = data["id"]
    return data["id"]


def create_session(client: httpx.Client, base_url: str, scene_id: str, title: str) -> str:
    response = client.post(
        f"{base_url}/api/agent/sessions",
        json={"scene_id": scene_id, "title": title, "settings": {}},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()["id"]


def codex_endpoint(extraction_kind: str) -> str:
    if extraction_kind == "graph":
        return "codex-extract"
    if extraction_kind == "facts":
        return "codex-fact-extract"
    raise ValueError(f"unsupported extraction_kind {extraction_kind!r}")


def stream_codex_extract(
    client: httpx.Client,
    base_url: str,
    session_id: str,
    attachment_ids: list[str],
    instructions: str | None,
    provider: str | None,
    model: str | None,
    extraction_kind: str,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    events: list[dict[str, Any]] = []
    current_event: str | None = None
    current_data: list[str] = []
    draft_counts = {
        "draft_entity_added": 0,
        "draft_relation_added": 0,
        "draft_group_added": 0,
        "draft_issue_added": 0,
        "draft_solution_added": 0,
        "draft_fact_added": 0,
    }

    def flush() -> dict[str, Any] | None:
        nonlocal current_event, current_data
        if not current_data:
            current_event = None
            return None
        raw = "\n".join(current_data)
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"type": current_event or "message", "raw": raw}
        if current_event and "event" not in payload:
            payload["event"] = current_event
        current_event = None
        current_data = []
        return payload

    payload: dict[str, Any] = {"attachment_ids": attachment_ids}
    if instructions:
        payload["instructions"] = instructions
    if provider and model:
        payload["provider"] = provider
        payload["model"] = model
    with client.stream(
        "POST",
        f"{base_url}/api/agent/sessions/{session_id}/{codex_endpoint(extraction_kind)}",
        json=payload,
        timeout=None,
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line == "":
                event = flush()
                if event is not None:
                    events.append(event)
                    event_type = str(event.get("type") or event.get("event") or "")
                    if event_type in draft_counts:
                        draft_counts[event_type] += 1
                        total_drafts = sum(draft_counts.values())
                        if total_drafts % 25 != 0:
                            continue
                        compact = {"type": "draft_progress", **draft_counts}
                    elif event_type not in {"phase", "done", "error"}:
                        continue
                    else:
                        compact = {
                            "type": event.get("type"),
                            "phase": event.get("phase"),
                            "summary": event.get("summary"),
                            "message": event.get("message"),
                        }
                    print(json.dumps(compact, ensure_ascii=False), flush=True)
                continue
            if line.startswith("event:"):
                current_event = line[len("event:") :].strip()
            elif line.startswith("data:"):
                current_data.append(line[len("data:") :].strip())
        event = flush()
        if event is not None:
            events.append(event)
    error_event = next((e for e in events if e.get("type") == "error" or e.get("event") == "error"), None)
    return events, error_event


def commit_session(client: httpx.Client, base_url: str, session_id: str) -> dict[str, Any]:
    response = client.post(f"{base_url}/api/agent/sessions/{session_id}/commit", timeout=120)
    response.raise_for_status()
    return response.json()


def summarize_events(events: list[dict[str, Any]]) -> dict[str, int]:
    keys = {
        "draft_entity_added": "entities",
        "draft_relation_added": "relations",
        "draft_group_added": "groups",
        "draft_issue_added": "issues",
        "draft_solution_added": "solutions",
        "draft_fact_added": "facts",
    }
    summary = dict.fromkeys(keys.values(), 0)
    for event in events:
        kind = event.get("type")
        if kind in keys:
            summary[keys[kind]] += 1
    return summary


def _batch_key(batch_index: int, batch: list[AttachmentChunk]) -> tuple[int, tuple[str, ...]]:
    return (batch_index, tuple(sorted({c.relative_path for c in batch})))


def load_committed_batch_keys(progress_path: Path) -> set[tuple[int, tuple[str, ...]]]:
    if not progress_path.exists():
        return set()
    committed: set[tuple[int, tuple[str, ...]]] = set()
    for line in progress_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("status") != "committed":
            continue
        batch_index = record.get("batch_index")
        source_files = record.get("source_files")
        if not isinstance(batch_index, int) or not isinstance(source_files, list):
            continue
        committed.add((batch_index, tuple(sorted(str(item) for item in source_files))))
    return committed


def load_failed_batch_counts(progress_path: Path) -> dict[tuple[int, tuple[str, ...]], int]:
    if not progress_path.exists():
        return {}
    failed: dict[tuple[int, tuple[str, ...]], int] = {}
    for line in progress_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("status") != "failed":
            continue
        batch_index = record.get("batch_index")
        source_files = record.get("source_files")
        if not isinstance(batch_index, int) or not isinstance(source_files, list):
            continue
        key = (batch_index, tuple(sorted(str(item) for item in source_files)))
        failed[key] = failed.get(key, 0) + 1
    return failed


def load_committed_chunk_hashes(progress_paths: list[Path]) -> set[str]:
    hashes: set[str] = set()
    for progress_path in progress_paths:
        if not progress_path.exists():
            continue
        for line in progress_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("status") != "committed":
                continue
            chunks = record.get("chunks")
            if not isinstance(chunks, list):
                continue
            for chunk in chunks:
                if not isinstance(chunk, dict):
                    continue
                text_sha256 = chunk.get("text_sha256")
                if isinstance(text_sha256, str) and text_sha256:
                    hashes.add(text_sha256)
    return hashes


def run_batches(
    *,
    base_url: str,
    scene_id: str,
    run_dir: Path,
    batches: list[list[AttachmentChunk]],
    start_batch: int,
    limit_batches: int | None,
    topic: str,
    instructions: str | None,
    provider: str | None,
    model: str | None,
    skip_committed: bool,
    continue_on_failure: bool,
    skip_failed_after: int | None,
    extraction_kind: str,
) -> None:
    progress_path = run_dir / "batch_progress.jsonl"
    extraction_instructions = instructions
    committed_batch_keys = load_committed_batch_keys(progress_path) if skip_committed else set()
    failed_batch_counts = load_failed_batch_counts(progress_path) if skip_failed_after else {}
    # Local BOT050 calls must not inherit HTTP(S)_PROXY from the shell; in
    # this environment that can route 127.0.0.1 through a proxy and return 502.
    with httpx.Client(trust_env=False) as client:
        health = client.get(f"{base_url}/api/health", timeout=10)
        health.raise_for_status()
        completed = 0
        for batch_index, batch in enumerate(batches, start=1):
            if batch_index < start_batch:
                continue
            if limit_batches is not None and completed >= limit_batches:
                break
            batch_key = _batch_key(batch_index, batch)
            if batch_key in committed_batch_keys:
                print(f"Skipping committed batch {batch_index}/{len(batches)}", flush=True)
                continue
            if skip_failed_after and failed_batch_counts.get(batch_key, 0) >= skip_failed_after:
                print(
                    f"Skipping failed batch {batch_index}/{len(batches)} "
                    f"after {failed_batch_counts[batch_key]} attempts",
                    flush=True,
                )
                continue
            print(f"\n=== Batch {batch_index}/{len(batches)} ({len(batch)} attachments) ===", flush=True)
            record: dict[str, Any] = {
                "batch_index": batch_index,
                "started_at": datetime.now().isoformat(),
                "source_files": sorted({c.relative_path for c in batch}),
                "chunks": [asdict(c) for c in batch],
            }
            try:
                for chunk in batch:
                    if not chunk.attachment_id:
                        upload_attachment(client, base_url, scene_id, chunk)
                session_id = create_session(
                    client,
                    base_url,
                    scene_id,
                    f"{topic} PolicyGraph {extraction_kind} batch {batch_index:03d}",
                )
                record["session_id"] = session_id
                record["attachment_ids"] = [c.attachment_id for c in batch]
                events, error_event = stream_codex_extract(
                    client,
                    base_url,
                    session_id,
                    [c.attachment_id for c in batch if c.attachment_id],
                    extraction_instructions,
                    provider,
                    model,
                    extraction_kind,
                )
                record["event_summary"] = summarize_events(events)
                record["done_event"] = next((e for e in reversed(events) if e.get("type") == "done"), None)
                if error_event:
                    record["status"] = "failed"
                    record["error"] = error_event
                elif (
                    record["done_event"]
                    and record["done_event"].get("stop_reason") == "max_iterations"
                ):
                    record["status"] = "failed"
                    record["error"] = "agent stopped at max_iterations before completing the turn"
                else:
                    record["commit"] = commit_session(client, base_url, session_id)
                    record["status"] = "committed"
            except Exception as exc:
                record["status"] = "failed"
                record["error"] = f"{type(exc).__name__}: {exc}"
            record["finished_at"] = datetime.now().isoformat()
            with progress_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            write_json(run_dir / "chunks_latest.json", [asdict(c) for batch_ in batches for c in batch_])
            completed += 1
            if record.get("status") != "committed":
                print(f"Batch {batch_index} failed: {record.get('error')}", file=sys.stderr, flush=True)
                failed_batch_counts[batch_key] = failed_batch_counts.get(batch_key, 0) + 1
                if not continue_on_failure:
                    break
                continue
            print(f"Committed batch {batch_index}: {record.get('commit')}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--scene-id", default=DEFAULT_SCENE_ID)
    parser.add_argument("--source-root", type=Path, default=SOURCE_ROOT)
    parser.add_argument("--topic", default=DEFAULT_TOPIC)
    parser.add_argument("--instructions")
    parser.add_argument("--provider")
    parser.add_argument("--model")
    parser.add_argument("--include-all-text", action="store_true")
    parser.add_argument(
        "--extraction-kind",
        choices=sorted(EXTRACTION_KINDS),
        default="graph",
        help="graph uses /codex-extract; facts uses /codex-fact-extract.",
    )
    parser.add_argument(
        "--exclude-path-contains",
        action="append",
        default=[],
        help="Exclude source files whose relative path contains this substring. Repeatable.",
    )
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--start-batch", type=int, default=1)
    parser.add_argument("--limit-batches", type=int)
    parser.add_argument("--rerun-committed", action="store_true")
    parser.add_argument("--continue-on-failure", action="store_true")
    parser.add_argument("--skip-failed-after", type=int)
    parser.add_argument("--batch-mode", choices=("source-file", "size"), default="source-file")
    parser.add_argument("--batch-max-chars", type=int, default=90_000)
    parser.add_argument("--batch-max-attachments", type=int, default=4)
    parser.add_argument("--min-source-index", type=int)
    parser.add_argument("--max-source-index", type=int)
    parser.add_argument(
        "--exclude-committed-chunks-from-progress",
        type=Path,
        action="append",
        default=[],
        help="Exclude chunks whose text_sha256 already appears in committed records in this progress log.",
    )
    args = parser.parse_args()

    if args.run_dir is None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        args.run_dir = EVIDENCE_DIR / f"D3_policy_graph_CHI_batch_run_{stamp}"
    args.run_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = args.run_dir / "source_manifest.json"
    chunks_path = args.run_dir / "chunks_latest.json"
    if manifest_path.exists() and chunks_path.exists():
        items = [SourceItem(**row) for row in json.loads(manifest_path.read_text(encoding="utf-8"))]
        chunks = [AttachmentChunk(**row) for row in json.loads(chunks_path.read_text(encoding="utf-8"))]
    else:
        items = build_manifest(
            args.source_root,
            include_all_text=args.include_all_text,
            exclude_substrings=args.exclude_path_contains,
        )
        selected_items = filter_source_items(items, args.min_source_index, args.max_source_index)
        chunks = write_prepared_texts(selected_items, args.run_dir)
        write_json(manifest_path, [asdict(i) for i in items])
        write_json(chunks_path, [asdict(c) for c in chunks])

    excluded_chunk_hashes = load_committed_chunk_hashes(args.exclude_committed_chunks_from_progress)
    if excluded_chunk_hashes:
        chunks = [chunk for chunk in chunks if chunk.text_sha256 not in excluded_chunk_hashes]
        write_json(chunks_path, [asdict(c) for c in chunks])

    batches = make_batches(
        chunks,
        max_chars=args.batch_max_chars,
        max_attachments=args.batch_max_attachments,
        batch_mode=args.batch_mode,
    )
    write_json(
        args.run_dir / "batch_plan.json",
        [
            {
                "batch_index": idx,
                "chunk_count": len(batch),
                "char_count": sum(c.char_count for c in batch),
                "source_file_count": len({c.relative_path for c in batch}),
                "source_files": sorted({c.relative_path for c in batch}),
            }
            for idx, batch in enumerate(batches, start=1)
        ],
    )

    included = [i for i in items if i.included]
    selected = filter_source_items(items, args.min_source_index, args.max_source_index)
    selected_included = [i for i in selected if i.included]
    prepared_sources = {c.source_index for c in chunks}
    summary = {
        "run_dir": str(args.run_dir),
        "source_root": str(args.source_root),
        "scene_id": args.scene_id,
        "topic": args.topic,
        "include_all_text": args.include_all_text,
        "extraction_kind": args.extraction_kind,
        "exclude_path_contains": args.exclude_path_contains,
        "min_source_index": args.min_source_index,
        "max_source_index": args.max_source_index,
        "source_files_total": len(items),
        "included_files": len(included),
        "excluded_files": len([i for i in items if not i.included]),
        "selected_source_files": len(selected),
        "selected_included_files": len(selected_included),
        "prepared_files": len(prepared_sources),
        "excluded_committed_chunks": len(excluded_chunk_hashes),
        "preparation_errors": [asdict(i) for i in selected_included if i.extraction_error],
        "chunks": len(chunks),
        "batches": len(batches),
        "batch_mode": args.batch_mode,
        "batch_max_chars": args.batch_max_chars,
        "batch_max_attachments": args.batch_max_attachments,
        "created_at": datetime.now().isoformat(),
    }
    write_json(args.run_dir / "run_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)

    if args.prepare_only or not args.run:
        return 0
    run_batches(
        base_url=args.base_url.rstrip("/"),
        scene_id=args.scene_id,
        run_dir=args.run_dir,
        batches=batches,
        start_batch=args.start_batch,
        limit_batches=args.limit_batches,
        topic=args.topic,
        instructions=args.instructions,
        provider=args.provider,
        model=args.model,
        skip_committed=not args.rerun_committed,
        continue_on_failure=args.continue_on_failure,
        skip_failed_after=args.skip_failed_after,
        extraction_kind=args.extraction_kind,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
