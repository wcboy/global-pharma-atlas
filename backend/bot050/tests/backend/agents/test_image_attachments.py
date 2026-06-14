"""Image attachment helpers for multimodal agent turns."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from bot050.agents.image_attachments import image_blocks_for_attachments
from bot050.persistence.models import Attachment
from bot050.persistence.repositories.attachments import AttachmentsRepo

if TYPE_CHECKING:
    import duckdb
    import pytest


def test_image_attachment_loads_as_base64_content_block(
    conn: duckdb.DuckDBPyConnection,
    populated_scene: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "attachments-root"
    scene_id = populated_scene["scene_id"]
    attachment_id = "att_img"
    raw = b"\x89PNG\r\n\x1a\n"
    rel = f"scenes/{scene_id}/attachments/{attachment_id}.png"
    target = root / rel
    target.parent.mkdir(parents=True)
    target.write_bytes(raw)
    monkeypatch.setenv("BOT050_ATTACHMENTS_ROOT", str(root))
    AttachmentsRepo(conn).insert(
        Attachment(
            id=attachment_id,
            scene_id=scene_id,
            filename="screen.png",
            mime_type="image/png",
            size_bytes=len(raw),
            sha256="unused",
            storage_path=rel,
            uploaded_at=datetime.now(tz=UTC),
        )
    )

    blocks = image_blocks_for_attachments(
        conn=conn,
        scene_id=scene_id,
        attachment_ids=[attachment_id],
    )

    assert blocks == [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": "iVBORw0KGgo=",
            },
        }
    ]
