"""Tests for /api/documents — upload, list, delete."""

from __future__ import annotations

import io
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def _scene(client: TestClient) -> str:
    sid: str = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    return sid


def test_upload_returns_document_id(client: TestClient) -> None:
    sid = _scene(client)
    files = {"file": ("note.md", io.BytesIO(b"hello"), "text/markdown")}
    data = {"scene_id": sid}
    r = client.post("/api/documents/upload", files=files, data=data)
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["filename"] == "note.md"
    assert body["scene_id"] == sid
    assert body["mime_type"] == "text/markdown"
    assert body["text_extracted"] is None  # extraction is M5+


def test_upload_persists_file_on_disk(client: TestClient) -> None:
    """The bytes uploaded land in the configured data_uploads_dir keyed
    by document id. Sec-2 dropped `file_path` from the public DTO so we
    glob the dir directly to verify the disk write."""
    from bot050.config import get_settings

    sid = _scene(client)
    files = {"file": ("a.txt", io.BytesIO(b"abcd"), "text/plain")}
    r = client.post("/api/documents/upload", files=files, data={"scene_id": sid})
    body = r.json()
    uploads = Path(get_settings().data_uploads_dir)
    matches = list(uploads.glob(f"{body['id']}*"))
    assert len(matches) == 1, f"expected exactly one file for {body['id']}, got {matches}"
    assert matches[0].read_bytes() == b"abcd"


def test_upload_response_does_not_leak_server_file_path(
    client: TestClient,
) -> None:
    """Sec-2: the on-disk absolute path is server-internal — the public
    DTO must not carry it. Frontend uses the document id + filename only."""
    sid = _scene(client)
    files = {"file": ("a.txt", io.BytesIO(b"x"), "text/plain")}
    body = client.post("/api/documents/upload", files=files, data={"scene_id": sid}).json()
    assert "file_path" not in body, body
    listed = client.get(f"/api/documents?scene_id={sid}").json()["items"]
    assert all("file_path" not in item for item in listed)


def test_upload_rejects_payload_over_limit(
    client: TestClient,
) -> None:
    """Sec-2: every upload entry point — attachments, documents, ingest
    — enforces the same 50MB ceiling so an unauthenticated single-user
    setup cannot fill the disk by accident."""
    from bot050.config import get_settings

    sid = _scene(client)
    over = b"x" * (get_settings().max_upload_bytes + 1)
    r = client.post(
        "/api/documents/upload",
        files={"file": ("big.bin", io.BytesIO(over), "application/octet-stream")},
        data={"scene_id": sid},
    )
    assert r.status_code == 413, r.json()
    assert r.json()["error_code"] == "PAYLOAD_TOO_LARGE"


def test_list_documents_filtered_by_scene(client: TestClient) -> None:
    s1 = _scene(client)
    s2 = client.post("/api/scenes", json={"name": "S2"}).json()["id"]
    client.post(
        "/api/documents/upload",
        files={"file": ("a.md", io.BytesIO(b"a"), "text/markdown")},
        data={"scene_id": s1},
    )
    client.post(
        "/api/documents/upload",
        files={"file": ("b.md", io.BytesIO(b"b"), "text/markdown")},
        data={"scene_id": s2},
    )
    body = client.get(f"/api/documents?scene_id={s1}").json()
    fnames = {d["filename"] for d in body["items"]}
    assert fnames == {"a.md"}


def test_delete_document_soft_deletes(client: TestClient) -> None:
    sid = _scene(client)
    did = client.post(
        "/api/documents/upload",
        files={"file": ("c.md", io.BytesIO(b"c"), "text/markdown")},
        data={"scene_id": sid},
    ).json()["id"]
    assert client.delete(f"/api/documents/{did}").status_code == 204
    body = client.get(f"/api/documents?scene_id={sid}").json()
    assert all(d["id"] != did for d in body["items"])


def test_delete_unknown_document_404(client: TestClient) -> None:
    r = client.delete("/api/documents/ghost")
    assert r.status_code == 404
    assert r.json()["error_code"] == "DOCUMENT_NOT_FOUND"
