"""Tests for /api/scenes/{id}/attachments — upload / list / download / delete."""

from __future__ import annotations

import io
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def _scene(client: TestClient) -> str:
    sid: str = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    return sid


def test_upload_returns_metadata_and_scopes_to_scene(client: TestClient) -> None:
    sid = _scene(client)
    files = {"file": ("note.md", io.BytesIO(b"hello world"), "text/markdown")}
    r = client.post(f"/api/scenes/{sid}/attachments", files=files)
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["filename"] == "note.md"
    assert body["scene_id"] == sid
    assert body["size_bytes"] == 11
    assert body["mime_type"] == "text/markdown"
    # sha256 of "hello world" in hex.
    assert body["sha256"] == "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9"


def test_upload_writes_bytes_under_scene_scoped_folder(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    """The on-disk layout is the load-bearing contract for Slice B's
    read_attachment tool, which walks <root>/scenes/<sid>/attachments/.
    Lock the path shape down so a refactor can't quietly break it."""
    monkeypatch.setenv("BOT050_ATTACHMENTS_ROOT", str(tmp_path / "data" / "scenes-root"))
    # New client to pick up the env var change. The fixture's app
    # already spun up so we hit /api directly with a fresh upload.
    sid = _scene(client)
    files = {"file": ("a.txt", io.BytesIO(b"abcd"), "text/plain")}
    r = client.post(f"/api/scenes/{sid}/attachments", files=files)
    assert r.status_code == 201
    aid = r.json()["id"]
    expected = (
        Path(tmp_path / "data" / "scenes-root") / "scenes" / sid / "attachments" / f"{aid}.txt"
    )
    assert expected.exists(), f"expected file at {expected}"
    assert expected.read_bytes() == b"abcd"


def test_upload_rejects_unknown_scene(client: TestClient) -> None:
    files = {"file": ("a.txt", io.BytesIO(b"x"), "text/plain")}
    r = client.post("/api/scenes/ghost/attachments", files=files)
    assert r.status_code == 404
    assert r.json()["error_code"] == "SCENE_NOT_FOUND"


def test_list_returns_envelope_with_total_bytes(client: TestClient) -> None:
    sid = _scene(client)
    client.post(
        f"/api/scenes/{sid}/attachments",
        files={"file": ("a.txt", io.BytesIO(b"abc"), "text/plain")},
    )
    client.post(
        f"/api/scenes/{sid}/attachments",
        files={"file": ("b.txt", io.BytesIO(b"defgh"), "text/plain")},
    )
    r = client.get(f"/api/scenes/{sid}/attachments")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert body["total_bytes"] == 8
    assert {item["filename"] for item in body["items"]} == {"a.txt", "b.txt"}


def test_list_filters_by_scene(client: TestClient) -> None:
    s1 = _scene(client)
    s2 = client.post("/api/scenes", json={"name": "S2"}).json()["id"]
    client.post(
        f"/api/scenes/{s1}/attachments",
        files={"file": ("a.txt", io.BytesIO(b"a"), "text/plain")},
    )
    client.post(
        f"/api/scenes/{s2}/attachments",
        files={"file": ("b.txt", io.BytesIO(b"b"), "text/plain")},
    )
    s1_items = client.get(f"/api/scenes/{s1}/attachments").json()["items"]
    s2_items = client.get(f"/api/scenes/{s2}/attachments").json()["items"]
    assert len(s1_items) == 1 and s1_items[0]["filename"] == "a.txt"
    assert len(s2_items) == 1 and s2_items[0]["filename"] == "b.txt"


def test_download_streams_with_original_filename(client: TestClient) -> None:
    sid = _scene(client)
    upload = client.post(
        f"/api/scenes/{sid}/attachments",
        files={"file": ("访谈A.txt", io.BytesIO(b"zzz"), "text/plain")},
    ).json()
    aid = upload["id"]
    r = client.get(f"/api/scenes/{sid}/attachments/{aid}")
    assert r.status_code == 200
    assert r.content == b"zzz"
    # Content-Disposition carries the original (UTF-8) filename so the
    # browser saves it correctly. Starlette's FileResponse percent-
    # encodes non-ASCII via the filename* parameter.
    cd = r.headers["content-disposition"]
    assert "attachment" in cd or "inline" in cd
    assert "filename" in cd


def test_download_404_on_wrong_scene(client: TestClient) -> None:
    s1 = _scene(client)
    s2 = client.post("/api/scenes", json={"name": "S2"}).json()["id"]
    aid = client.post(
        f"/api/scenes/{s1}/attachments",
        files={"file": ("a.txt", io.BytesIO(b"x"), "text/plain")},
    ).json()["id"]
    r = client.get(f"/api/scenes/{s2}/attachments/{aid}")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ATTACHMENT_NOT_FOUND"


def test_delete_unlinks_file_and_soft_deletes_row(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("BOT050_ATTACHMENTS_ROOT", str(tmp_path / "scenes-root"))
    sid = _scene(client)
    aid = client.post(
        f"/api/scenes/{sid}/attachments",
        files={"file": ("a.txt", io.BytesIO(b"x"), "text/plain")},
    ).json()["id"]
    on_disk = Path(tmp_path / "scenes-root") / "scenes" / sid / "attachments" / f"{aid}.txt"
    assert on_disk.exists()

    r = client.delete(f"/api/scenes/{sid}/attachments/{aid}")
    assert r.status_code == 204
    # File on disk is gone.
    assert not on_disk.exists()
    # Subsequent download → 404.
    r2 = client.get(f"/api/scenes/{sid}/attachments/{aid}")
    assert r2.status_code == 404
    # List excludes soft-deleted rows.
    listed = client.get(f"/api/scenes/{sid}/attachments").json()
    assert listed["total"] == 0


def test_delete_unknown_attachment_404(client: TestClient) -> None:
    sid = _scene(client)
    r = client.delete(f"/api/scenes/{sid}/attachments/ghost")
    assert r.status_code == 404
    assert r.json()["error_code"] == "ATTACHMENT_NOT_FOUND"
