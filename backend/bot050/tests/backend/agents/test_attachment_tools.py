"""list_attachments + read_attachment — Phase C Slice B.

Covers mime/extension dispatch, head/full truncation, gbk fallback,
deleted/wrong-scene/missing-on-disk error paths, and the unsupported
hint shape for audio/image.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from bot050.agents.tools.attachments import (
    _HEAD_CHAR_CAP,
    _list_attachments,
    _ListAttachmentsInput,
    _read_attachment,
    _ReadAttachmentInput,
)
from bot050.agents.tools.registry import ToolContext
from bot050.persistence.ids import new_id
from bot050.persistence.models import Attachment, Scene
from bot050.persistence.repositories.attachments import AttachmentsRepo
from bot050.persistence.repositories.scenes import ScenesRepo

if TYPE_CHECKING:
    import duckdb


def _ctx(conn: duckdb.DuckDBPyConnection, scene_id: str) -> ToolContext:
    return ToolContext(conn=conn, scene_id=scene_id, session_id=new_id())


def _make_scene(conn: duckdb.DuckDBPyConnection) -> str:
    sid = new_id()
    ts = datetime.now(tz=UTC)
    # Scene.name is uniquely constrained — derive from the id so tests
    # can spin up multiple scenes per case.
    ScenesRepo(conn).insert(Scene(id=sid, name=f"S-{sid}", created_at=ts, updated_at=ts))
    return sid


def _attach(
    conn: duckdb.DuckDBPyConnection,
    *,
    scene_id: str,
    root: Path,
    filename: str,
    mime: str | None,
    payload: bytes,
) -> Attachment:
    """Insert an Attachment row + write bytes to disk under root."""
    aid = new_id()
    suffix = Path(filename).suffix
    rel = f"scenes/{scene_id}/attachments/{aid}{suffix}"
    abs_path = root / rel
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    abs_path.write_bytes(payload)
    att = Attachment(
        id=aid,
        scene_id=scene_id,
        filename=filename,
        mime_type=mime,
        size_bytes=len(payload),
        sha256="0" * 64,
        storage_path=rel,
        uploaded_at=datetime.now(tz=UTC),
    )
    AttachmentsRepo(conn).insert(att)
    return att


@pytest.fixture
def attach_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point settings.attachments_root at a per-test temp dir."""
    root = tmp_path / "att-root"
    root.mkdir()
    monkeypatch.setenv("BOT050_ATTACHMENTS_ROOT", str(root))
    return root


# -------- list_attachments --------


@pytest.mark.asyncio
async def test_list_attachments_empty_when_no_uploads(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid = _make_scene(conn)
    result, events = await _list_attachments(_ctx(conn, sid), _ListAttachmentsInput())
    assert events == []
    assert result == {"scene_id": sid, "total": 0, "items": []}


@pytest.mark.asyncio
async def test_list_attachments_returns_kind_for_each(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid = _make_scene(conn)
    _attach(conn, scene_id=sid, root=attach_root, filename="a.txt", mime="text/plain", payload=b"x")
    _attach(
        conn,
        scene_id=sid,
        root=attach_root,
        filename="b.pdf",
        mime="application/pdf",
        payload=b"%PDF-",
    )
    _attach(conn, scene_id=sid, root=attach_root, filename="c.mp3", mime="audio/mpeg", payload=b"")

    result, _ = await _list_attachments(_ctx(conn, sid), _ListAttachmentsInput())
    by_name = {item["filename"]: item for item in result["items"]}
    assert by_name["a.txt"]["kind"] == "text"
    assert by_name["b.pdf"]["kind"] == "pdf"
    assert by_name["c.mp3"]["kind"] == "audio"
    assert result["total"] == 3


@pytest.mark.asyncio
async def test_list_attachments_excludes_other_scene(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid_a = _make_scene(conn)
    sid_b = _make_scene(conn)
    _attach(
        conn, scene_id=sid_a, root=attach_root, filename="a.txt", mime="text/plain", payload=b"hi"
    )
    _attach(
        conn, scene_id=sid_b, root=attach_root, filename="b.txt", mime="text/plain", payload=b"hi"
    )

    result, _ = await _list_attachments(_ctx(conn, sid_a), _ListAttachmentsInput())
    assert {item["filename"] for item in result["items"]} == {"a.txt"}


# -------- read_attachment: text dispatch --------


@pytest.mark.asyncio
async def test_read_text_utf8(conn: duckdb.DuckDBPyConnection, attach_root: Path) -> None:
    sid = _make_scene(conn)
    att = _attach(
        conn,
        scene_id=sid,
        root=attach_root,
        filename="note.md",
        mime="text/markdown",
        payload="你好,世界".encode(),
    )
    result, _ = await _read_attachment(_ctx(conn, sid), _ReadAttachmentInput(attachment_id=att.id))
    assert result["text"] == "你好,世界"
    assert result["kind"] == "text"
    assert result["truncated"] is False
    assert result["char_count"] == 5


@pytest.mark.asyncio
async def test_read_text_gbk_fallback(conn: duckdb.DuckDBPyConnection, attach_root: Path) -> None:
    sid = _make_scene(conn)
    payload = "测试GBK编码".encode("gbk")
    att = _attach(
        conn,
        scene_id=sid,
        root=attach_root,
        filename="legacy.txt",
        mime="text/plain",
        payload=payload,
    )
    result, _ = await _read_attachment(_ctx(conn, sid), _ReadAttachmentInput(attachment_id=att.id))
    assert "测试GBK编码" in result["text"]


@pytest.mark.asyncio
async def test_read_uses_extension_when_mime_is_octet_stream(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    """Windows browsers send application/octet-stream for .md files;
    extension must win so the agent gets text, not 'unsupported'."""
    sid = _make_scene(conn)
    att = _attach(
        conn,
        scene_id=sid,
        root=attach_root,
        filename="readme.md",
        mime="application/octet-stream",
        payload=b"# Heading\n\nbody",
    )
    result, _ = await _read_attachment(_ctx(conn, sid), _ReadAttachmentInput(attachment_id=att.id))
    assert result["kind"] == "text"
    assert "Heading" in result["text"]


# -------- read_attachment: pdf / docx --------


@pytest.mark.asyncio
async def test_read_pdf(conn: duckdb.DuckDBPyConnection, attach_root: Path, tmp_path: Path) -> None:
    """Use pypdf to write a 1-page PDF with known text, then read it back."""
    from pypdf import PdfWriter

    src = tmp_path / "src.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with open(src, "wb") as fh:
        writer.write(fh)

    sid = _make_scene(conn)
    att = _attach(
        conn,
        scene_id=sid,
        root=attach_root,
        filename="doc.pdf",
        mime="application/pdf",
        payload=src.read_bytes(),
    )

    result, _ = await _read_attachment(_ctx(conn, sid), _ReadAttachmentInput(attachment_id=att.id))
    # Blank page extracts no text but the page header annotation should be there.
    assert result["kind"] == "pdf"
    assert "page 1" in result["text"]
    assert "error" not in result


@pytest.mark.asyncio
async def test_read_docx(
    conn: duckdb.DuckDBPyConnection, attach_root: Path, tmp_path: Path
) -> None:
    from docx import Document

    src = tmp_path / "src.docx"
    doc = Document()
    doc.add_paragraph("第一段文字")
    doc.add_paragraph("第二段文字")
    doc.save(str(src))

    sid = _make_scene(conn)
    att = _attach(
        conn,
        scene_id=sid,
        root=attach_root,
        filename="doc.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        payload=src.read_bytes(),
    )

    result, _ = await _read_attachment(_ctx(conn, sid), _ReadAttachmentInput(attachment_id=att.id))
    assert result["kind"] == "docx"
    assert "第一段文字" in result["text"]
    assert "第二段文字" in result["text"]


# -------- read_attachment: unsupported types --------


@pytest.mark.asyncio
async def test_read_audio_returns_unsupported_hint(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid = _make_scene(conn)
    att = _attach(
        conn,
        scene_id=sid,
        root=attach_root,
        filename="clip.mp3",
        mime="audio/mpeg",
        payload=b"\x00\x01",
    )
    result, _ = await _read_attachment(_ctx(conn, sid), _ReadAttachmentInput(attachment_id=att.id))
    assert result["unsupported"] is True
    assert "音频" in result["hint"]
    assert "text" not in result


@pytest.mark.asyncio
async def test_read_image_returns_unsupported_hint(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid = _make_scene(conn)
    att = _attach(
        conn,
        scene_id=sid,
        root=attach_root,
        filename="pic.png",
        mime="image/png",
        payload=b"\x89PNG",
    )
    result, _ = await _read_attachment(_ctx(conn, sid), _ReadAttachmentInput(attachment_id=att.id))
    assert result["unsupported"] is True
    assert "OCR" in result["hint"] or "视觉" in result["hint"]


@pytest.mark.asyncio
async def test_read_unknown_extension_returns_unsupported(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid = _make_scene(conn)
    att = _attach(
        conn,
        scene_id=sid,
        root=attach_root,
        filename="weird.xyz",
        mime="application/x-mystery",
        payload=b"???",
    )
    result, _ = await _read_attachment(_ctx(conn, sid), _ReadAttachmentInput(attachment_id=att.id))
    assert result["unsupported"] is True


# -------- read_attachment: error paths --------


@pytest.mark.asyncio
async def test_read_unknown_id_returns_error(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid = _make_scene(conn)
    result, _ = await _read_attachment(
        _ctx(conn, sid), _ReadAttachmentInput(attachment_id="does-not-exist")
    )
    assert "error" in result and "not found" in result["error"]


@pytest.mark.asyncio
async def test_read_wrong_scene_returns_error(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid_a = _make_scene(conn)
    sid_b = _make_scene(conn)
    att = _attach(
        conn, scene_id=sid_b, root=attach_root, filename="x.txt", mime="text/plain", payload=b"x"
    )
    result, _ = await _read_attachment(
        _ctx(conn, sid_a), _ReadAttachmentInput(attachment_id=att.id)
    )
    assert "different scene" in result["error"]


@pytest.mark.asyncio
async def test_read_deleted_returns_error(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid = _make_scene(conn)
    att = _attach(
        conn, scene_id=sid, root=attach_root, filename="x.txt", mime="text/plain", payload=b"x"
    )
    AttachmentsRepo(conn).soft_delete(att.id)
    result, _ = await _read_attachment(_ctx(conn, sid), _ReadAttachmentInput(attachment_id=att.id))
    assert "deleted" in result["error"]


@pytest.mark.asyncio
async def test_read_file_missing_on_disk_returns_error(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid = _make_scene(conn)
    att = _attach(
        conn, scene_id=sid, root=attach_root, filename="x.txt", mime="text/plain", payload=b"x"
    )
    (attach_root / att.storage_path).unlink()
    result, _ = await _read_attachment(_ctx(conn, sid), _ReadAttachmentInput(attachment_id=att.id))
    assert "missing on disk" in result["error"]


# -------- truncation --------


@pytest.mark.asyncio
async def test_head_mode_truncates_at_cap(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid = _make_scene(conn)
    big = ("a" * (_HEAD_CHAR_CAP + 100)).encode("utf-8")
    att = _attach(
        conn, scene_id=sid, root=attach_root, filename="big.txt", mime="text/plain", payload=big
    )

    result, _ = await _read_attachment(
        _ctx(conn, sid),
        _ReadAttachmentInput(attachment_id=att.id, mode="head"),
    )
    assert result["truncated"] is True
    assert len(result["text"]) == _HEAD_CHAR_CAP
    assert result["char_count"] == _HEAD_CHAR_CAP + 100


@pytest.mark.asyncio
async def test_full_mode_skips_truncation(
    conn: duckdb.DuckDBPyConnection, attach_root: Path
) -> None:
    sid = _make_scene(conn)
    big = ("b" * (_HEAD_CHAR_CAP + 100)).encode("utf-8")
    att = _attach(
        conn, scene_id=sid, root=attach_root, filename="big.txt", mime="text/plain", payload=big
    )

    result, _ = await _read_attachment(
        _ctx(conn, sid),
        _ReadAttachmentInput(attachment_id=att.id, mode="full"),
    )
    assert result["truncated"] is False
    assert len(result["text"]) == _HEAD_CHAR_CAP + 100
