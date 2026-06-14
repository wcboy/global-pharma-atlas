"""Test DocumentsRepo: insert, fetch, list-by-scene, soft-delete."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Document
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.documents import DocumentsRepo

if TYPE_CHECKING:
    import duckdb


def _seed_scenes(conn: duckdb.DuckDBPyConnection, *scene_ids: str) -> None:
    """Insert bare-minimum scene rows to satisfy FK for documents.scene_id."""
    ts = now()
    for sid in scene_ids:
        conn.execute(
            "INSERT INTO scenes(id, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
            [sid, sid, ts, ts],
        )


def _doc(filename: str, scene_id: str | None = None) -> Document:
    return Document(
        id=new_id(),
        filename=filename,
        mime_type="text/plain",
        scene_id=scene_id,
        uploaded_at=now(),
    )


def test_insert_and_get(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = DocumentsRepo(migrated_conn)
    d = _doc("访谈A.docx")
    repo.insert(d)
    back = repo.get(d.id)
    assert back.filename == "访谈A.docx"


def test_list_by_scene(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    _seed_scenes(migrated_conn, "s1", "s2")
    repo = DocumentsRepo(migrated_conn)
    repo.insert(_doc("a.txt", "s1"))
    repo.insert(_doc("b.txt", "s2"))
    repo.insert(_doc("c.txt", None))
    s1_docs = repo.list_by_scene("s1")
    assert len(s1_docs) == 1 and s1_docs[0].filename == "a.txt"


def test_update_text_extracted(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = DocumentsRepo(migrated_conn)
    d = _doc("a.txt")
    repo.insert(d)
    repo.update_extracted(d.id, text="hello world", language="en", ingestor_used="markdown")
    back = repo.get(d.id)
    assert back.text_extracted == "hello world"
    assert back.language == "en"


def test_soft_delete(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    _seed_scenes(migrated_conn, "s1")
    repo = DocumentsRepo(migrated_conn)
    d = _doc("a.txt", "s1")
    repo.insert(d)
    repo.soft_delete(d.id)
    assert repo.list_by_scene("s1") == []
