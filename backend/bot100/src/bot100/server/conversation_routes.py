"""
BOT100 conversation REST routes.

Mounted by ``chat_server.py`` after the global ``ConversationStore`` is built.
All routes are sandboxed via ``ConversationStore`` (see its docstring) — paths
never leak outside ``BOT100_HOME/data/conversations/``.

Routes
------
GET    /api/bot100/conv                  list conversations (search, limit)
POST   /api/bot100/conv                  create new conversation
GET    /api/bot100/conv/{cid}            get meta + messages
PATCH  /api/bot100/conv/{cid}            update title/provider/system
DELETE /api/bot100/conv/{cid}            delete conversation + files
POST   /api/bot100/conv/{cid}/files      upload a file (multipart)
GET    /api/bot100/conv/{cid}/files      list files for conv
GET    /api/bot100/conv/{cid}/files/{fid}    download file
DELETE /api/bot100/conv/{cid}/files/{fid}    remove file
POST   /api/bot100/conv/{cid}/checkpoint     save a snapshot
"""
from __future__ import annotations

import logging
import mimetypes
from typing import Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from bot100.harness.conversation_store import ConversationMeta, ConversationStore

logger = logging.getLogger("BOT100_ConvRoutes")

router = APIRouter(prefix="/api/bot100/conv", tags=["conversations"])

# Module-level singleton, set by init_conversation_store() at app boot.
_STORE: Optional[ConversationStore] = None


def init_conversation_store(data_dir: str) -> ConversationStore:
    """Initialise the singleton store. Call once from chat_server.py."""
    global _STORE
    _STORE = ConversationStore(data_dir)
    logger.info("ConversationStore mounted at %s/conversations", data_dir)
    return _STORE


def get_store() -> ConversationStore:
    if _STORE is None:
        raise RuntimeError("ConversationStore not initialised — call init_conversation_store() first")
    return _STORE


# ── Request/response schemas ────────────────────────────────────────────


class CreateConversationRequest(BaseModel):
    title: str = ""
    provider: Optional[str] = None
    system: str = ""


class UpdateConversationRequest(BaseModel):
    title: Optional[str] = None
    provider: Optional[str] = None
    system: Optional[str] = None


def _meta_to_dict(meta: ConversationMeta, *, with_messages: bool = False) -> dict[str, Any]:
    """Serialise meta + (optionally) the full message log."""
    out = meta.as_dict()
    if with_messages:
        out["messages"] = get_store().read_messages(meta.conv_id)
    return out


# ── CRUD ────────────────────────────────────────────────────────────────


@router.get("")
def list_conversations(
    limit: int = Query(default=100, ge=1, le=500),
    search: str = Query(default=""),
) -> list[dict[str, Any]]:
    metas = get_store().list_conversations(limit=limit, search=search)
    return [_meta_to_dict(m) for m in metas]


@router.post("")
def create_conversation(req: CreateConversationRequest) -> dict[str, Any]:
    meta = get_store().create(
        title=req.title,
        provider=req.provider,
        system=req.system,
    )
    return _meta_to_dict(meta)


@router.get("/{conv_id}")
def get_conversation(conv_id: str) -> dict[str, Any]:
    store = get_store()
    meta = store.get_meta(conv_id)
    if meta is None:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")
    return _meta_to_dict(meta, with_messages=True)


@router.patch("/{conv_id}")
def update_conversation(conv_id: str, req: UpdateConversationRequest) -> dict[str, Any]:
    store = get_store()
    if store.get_meta(conv_id) is None:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")
    payload = req.model_dump(exclude_unset=True, exclude_none=True)
    meta = store.update_meta(conv_id, **payload)
    if meta is None:
        raise HTTPException(status_code=500, detail="Update failed")
    return _meta_to_dict(meta)


@router.delete("/{conv_id}")
def delete_conversation(conv_id: str) -> dict[str, Any]:
    ok = get_store().delete(conv_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")
    return {"ok": True, "conv_id": conv_id}


# ── Files (per-conversation upload) ─────────────────────────────────────


@router.get("/{conv_id}/files")
def list_files(conv_id: str) -> list[dict[str, Any]]:
    store = get_store()
    meta = store.get_meta(conv_id)
    if meta is None:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")
    return [
        {
            "file_id": f.file_id,
            "filename": f.filename,
            "size": f.size,
            "mime_type": f.mime_type,
            "created_at": f.created_at,
        }
        for f in meta.files
    ]


@router.post("/{conv_id}/files")
async def upload_file(
    conv_id: str,
    file: UploadFile = File(...),
    note: str = Form(default=""),  # noqa: ARG001 — currently unused, reserved for description
) -> dict[str, Any]:
    store = get_store()
    if store.get_meta(conv_id) is None:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")

    data = await file.read()
    if len(data) == 0:
        raise HTTPException(status_code=400, detail="Empty file")
    if len(data) > 50 * 1024 * 1024:  # 50 MB cap
        raise HTTPException(status_code=413, detail="File exceeds 50 MB limit")

    mime = file.content_type or mimetypes.guess_type(file.filename or "")[0] or "application/octet-stream"
    fm = store.add_file(
        conv_id=conv_id,
        filename=file.filename or "untitled",
        data=data,
        mime_type=mime,
    )
    return {
        "file_id": fm.file_id,
        "filename": fm.filename,
        "size": fm.size,
        "mime_type": fm.mime_type,
        "created_at": fm.created_at,
    }


@router.get("/{conv_id}/files/{file_id}")
def download_file(conv_id: str, file_id: str):
    store = get_store()
    path = store.get_file_path(conv_id, file_id)
    if path is None:
        raise HTTPException(status_code=404, detail="File not found")
    fm = store.get_file_meta(conv_id, file_id)
    return FileResponse(
        path,
        media_type=fm.mime_type if fm else "application/octet-stream",
        filename=fm.filename if fm else "download",
    )


@router.delete("/{conv_id}/files/{file_id}")
def delete_file(conv_id: str, file_id: str) -> dict[str, Any]:
    if not get_store().remove_file(conv_id, file_id):
        raise HTTPException(status_code=404, detail="File not found")
    return {"ok": True, "conv_id": conv_id, "file_id": file_id}


# ── Checkpoints ─────────────────────────────────────────────────────────


class CheckpointRequest(BaseModel):
    name: str = Field(default="manual")
    payload: dict[str, Any] = Field(default_factory=dict)


@router.post("/{conv_id}/checkpoint")
def save_checkpoint(conv_id: str, req: CheckpointRequest) -> dict[str, Any]:
    store = get_store()
    if store.get_meta(conv_id) is None:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")
    ckpt_id = store.save_checkpoint(conv_id, req.name, req.payload)
    return {"ckpt_id": ckpt_id}


@router.get("/{conv_id}/checkpoints")
def list_checkpoints(conv_id: str) -> list[dict[str, Any]]:
    store = get_store()
    if store.get_meta(conv_id) is None:
        raise HTTPException(status_code=404, detail=f"Conversation {conv_id} not found")
    return store.list_checkpoints(conv_id)


__all__ = ["router", "init_conversation_store", "get_store"]
