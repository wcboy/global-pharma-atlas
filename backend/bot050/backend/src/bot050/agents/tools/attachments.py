"""Attachment-reading tools for the agent — Phase C Slice B.

Two tools that let the agent see and ingest user-uploaded files:
  - list_attachments:  what files are attached to the current scene
  - read_attachment:   load text content of a specific file by id

The upload itself is a chat-panel action (Slice C); these tools just
expose what's already on disk under
``<attachments_root>/scenes/<scene_id>/attachments/`` to the model.

Mime/extension dispatch:
  - text-like (txt/md/csv/json/log/yaml/xml/html/source code)
        → utf-8 decode (gbk fallback for legacy CN files)
  - application/pdf → pypdf text extraction (page-by-page)
  - .docx → python-docx paragraph join
  - audio → not supported in this slice; tool returns a hint
  - image → not returned as text; image bytes are inlined into the
        vision-capable model request on the turn where the user sends them

Returned text is capped at 30_000 chars in default ``mode="head"`` so a
long PDF can't blow the agent's context. The agent re-calls with
``mode="full"`` if it needs the whole thing.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from bot050.agents.tools.registry import (
    ToolContext,
    ToolDefinition,
    ToolReturn,
    tool_registry,
)
from bot050.api.request_scope import get_attachment_disk_user_id
from bot050.api.user_paths import attachments_disk_root_for_user
from bot050.persistence.repositories.attachments import AttachmentsRepo
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound

if TYPE_CHECKING:
    from bot050.persistence.models import Attachment


# Default head-mode cap. ~30k chars ≈ 7-8k GLM tokens — leaves headroom
# in the 128k context for the rest of the conversation. mode="full"
# bypasses the cap (file size is already 50MB-bounded at upload time).
_HEAD_CHAR_CAP = 30_000


# Extension sets per family. Mime types from UploadFile.content_type are
# browser-supplied and unreliable (Windows often sends application/octet-stream
# for .md), so we lean on extension first and only consult mime as a fallback.
_TEXT_EXTS = {
    ".txt",
    ".md",
    ".markdown",
    ".csv",
    ".tsv",
    ".log",
    ".json",
    ".yaml",
    ".yml",
    ".xml",
    ".html",
    ".htm",
    ".rst",
    ".ini",
    ".toml",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".java",
    ".go",
    ".rs",
    ".c",
    ".h",
    ".cpp",
    ".sql",
    ".sh",
}
_PDF_EXTS = {".pdf"}
_DOCX_EXTS = {".docx"}
_AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff"}


def _kind(att: Attachment) -> str:
    """Resolve which extractor to use for this file.

    Returns one of: text, pdf, docx, audio, image, unknown.
    """
    suffix = Path(att.filename).suffix.lower()
    mime = (att.mime_type or "").lower()

    if (
        suffix in _TEXT_EXTS
        or mime.startswith("text/")
        or mime
        in {
            "application/json",
            "application/xml",
            "application/yaml",
        }
    ):
        return "text"
    if suffix in _PDF_EXTS or mime == "application/pdf":
        return "pdf"
    if suffix in _DOCX_EXTS or mime == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ):
        return "docx"
    if suffix in _AUDIO_EXTS or mime.startswith("audio/"):
        return "audio"
    if suffix in _IMAGE_EXTS or mime.startswith("image/"):
        return "image"
    return "unknown"


def _decode_text(raw: bytes) -> str:
    """utf-8 first, then gbk for legacy CN docs, else replace."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("gbk")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    for i, page in enumerate(reader.pages, start=1):
        parts.append(f"--- page {i} ---")
        parts.append(page.extract_text() or "")
    return "\n".join(parts).strip()


def _read_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    return "\n".join(p.text for p in doc.paragraphs if p.text)


# -------- list_attachments --------


class _ListAttachmentsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # No fields — always lists the active scene's attachments.


async def _list_attachments(ctx: ToolContext, _: _ListAttachmentsInput) -> ToolReturn:
    rows = AttachmentsRepo(ctx.conn).list_by_scene(ctx.scene_id)
    items = [
        {
            "id": a.id,
            "filename": a.filename,
            "mime_type": a.mime_type,
            "size_bytes": a.size_bytes,
            "uploaded_at": a.uploaded_at.isoformat(),
            "kind": _kind(a),
        }
        for a in rows
    ]
    return {
        "scene_id": ctx.scene_id,
        "total": len(items),
        "items": items,
    }, []


# -------- read_attachment --------


class _ReadAttachmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attachment_id: str = Field(description="ID of the attachment to read (from list_attachments).")
    mode: Literal["head", "full"] = Field(
        default="head",
        description=(
            "head (default): truncate to ~30k chars for context safety. "
            "full: return everything (still bounded by upload's 50MB cap)."
        ),
    )


async def _read_attachment(ctx: ToolContext, inp: _ReadAttachmentInput) -> ToolReturn:
    repo = AttachmentsRepo(ctx.conn)
    try:
        att = repo.get(inp.attachment_id)
    except RepoNotFound:
        return {"error": f"attachment {inp.attachment_id!r} not found"}, []

    if att.scene_id != ctx.scene_id:
        return {"error": (f"attachment {inp.attachment_id!r} belongs to a different scene")}, []
    if att.deleted_at is not None:
        return {"error": f"attachment {inp.attachment_id!r} has been deleted"}, []

    abs_path = attachments_disk_root_for_user(get_attachment_disk_user_id()) / att.storage_path
    if not abs_path.exists():
        return {
            "error": (
                f"attachment {inp.attachment_id!r} row exists but the file at "
                f"{att.storage_path!r} is missing on disk"
            )
        }, []

    base: dict[str, Any] = {
        "id": att.id,
        "filename": att.filename,
        "mime_type": att.mime_type,
        "size_bytes": att.size_bytes,
    }

    kind = _kind(att)
    if kind == "audio":
        return {
            **base,
            "unsupported": True,
            "hint": "音频文件需要先转写为文字 — 该能力将在后续切片(Slice F)上线。",
        }, []
    if kind == "image":
        return {
            **base,
            "unsupported": True,
            "hint": (
                "图片文件不会通过 read_attachment 返回文字;当用户把图片随消息发送时,"
                "系统会把图片像素直接传给支持视觉输入的模型。请基于会话里的图片内容作答,"
                "不要要求用户另传文字版本。"
            ),
        }, []

    try:
        if kind == "text":
            text = _decode_text(abs_path.read_bytes())
        elif kind == "pdf":
            text = _read_pdf(abs_path)
        elif kind == "docx":
            text = _read_docx(abs_path)
        else:
            return {
                **base,
                "unsupported": True,
                "hint": (
                    f"不支持该文件类型 (扩展名 {Path(att.filename).suffix or '无'})。"
                    "请先转换为 txt / md / pdf / docx。"
                ),
            }, []
    except Exception as exc:
        return {
            **base,
            "error": f"读取文件失败: {type(exc).__name__}: {exc}",
        }, []

    char_count = len(text)
    truncated = inp.mode == "head" and char_count > _HEAD_CHAR_CAP
    if truncated:
        text = text[:_HEAD_CHAR_CAP]

    return {
        **base,
        "kind": kind,
        "char_count": char_count,
        "truncated": truncated,
        "text": text,
    }, []


# -------- registration --------


REGISTERED_ATTACHMENT_TOOLS: list[ToolDefinition] = [
    ToolDefinition(
        name="list_attachments",
        description=(
            "List files the user has uploaded to this scene. Returns id, "
            "filename, size, mime_type, and a kind tag (text/pdf/docx/"
            "audio/image/unknown). ALWAYS call this first when the user "
            "mentions an uploaded file or asks you to summarize/extract from "
            "documents — you don't see attachments unless you query for them."
        ),
        input_schema=_ListAttachmentsInput,
        handler=_list_attachments,
    ),
    ToolDefinition(
        name="read_attachment",
        description=(
            "Load the text content of one attachment by id. Default mode="
            "'head' truncates at 30k chars (use 'full' if you really need "
            "the whole document). Supports text/markdown/csv/json, PDF "
            "(via pypdf), and .docx (via python-docx). Audio and image "
            "files return an 'unsupported' hint instead of text; images "
            "attached to the current turn are passed inline to vision-capable "
            "models. Use the "
            "extracted text to call add_entity / add_relation / add_group "
            "tools — DON'T paste the raw text back to the user."
        ),
        input_schema=_ReadAttachmentInput,
        handler=_read_attachment,
    ),
]


def register_attachment_tools() -> None:
    """Idempotent — safe to call across tests that clear the registry."""
    for td in REGISTERED_ATTACHMENT_TOOLS:
        if td.name in tool_registry.names():
            continue
        tool_registry.register(td)


register_attachment_tools()
