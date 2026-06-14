"""Test AttachmentsRepo: insert, fetch, list-by-scene, soft-delete."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Attachment
from bot050.persistence.repositories.attachments import AttachmentsRepo
from bot050.persistence.repositories.base import now

if TYPE_CHECKING:
    import duckdb


def _seed_scenes(conn: duckdb.DuckDBPyConnection, *scene_ids: str) -> None:
    """Insert bare-minimum scene rows to satisfy FK for attachments.scene_id."""
    ts = now()
    for sid in scene_ids:
        conn.execute(
            "INSERT INTO scenes(id, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
            [sid, sid, ts, ts],
        )


def _att(scene_id: str, filename: str = "x.pdf") -> Attachment:
    aid = new_id()
    return Attachment(
        id=aid,
        scene_id=scene_id,
        filename=filename,
        mime_type="application/pdf",
        size_bytes=42,
        sha256="abc123",
        storage_path=f"scenes/{scene_id}/attachments/{aid}.pdf",
        uploaded_at=now(),
    )


def test_insert_and_get(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    _seed_scenes(migrated_conn, "s1")
    repo = AttachmentsRepo(migrated_conn)
    a = _att("s1", "访谈A.pdf")
    repo.insert(a)
    back = repo.get(a.id)
    assert back.filename == "访谈A.pdf"
    assert back.size_bytes == 42
    assert back.sha256 == "abc123"
    assert back.deleted_at is None


def test_list_by_scene_filters_other_scenes(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    _seed_scenes(migrated_conn, "s1", "s2")
    repo = AttachmentsRepo(migrated_conn)
    repo.insert(_att("s1", "a.pdf"))
    repo.insert(_att("s1", "b.pdf"))
    repo.insert(_att("s2", "c.pdf"))
    rows = repo.list_by_scene("s1")
    assert len(rows) == 2
    assert {r.filename for r in rows} == {"a.pdf", "b.pdf"}


def test_list_by_scene_excludes_soft_deleted(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    _seed_scenes(migrated_conn, "s1")
    repo = AttachmentsRepo(migrated_conn)
    a = _att("s1")
    repo.insert(a)
    repo.soft_delete(a.id)
    assert repo.list_by_scene("s1") == []
    # Direct GET still finds it; soft-delete is reversible-by-policy
    # (we just don't list it).
    back = repo.get(a.id)
    assert back.deleted_at is not None
