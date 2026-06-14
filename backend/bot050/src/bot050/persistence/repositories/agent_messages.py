"""AgentMessagesRepo — append-only chat history per session.

Messages are persisted in arrival order. The runner replays history by
calling list_by_session(id) and feeding each row's content blocks back
to the model on the next turn — this is what makes the agent
multi-turn-aware after a page refresh.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import AgentMessage
from bot050.persistence.repositories.base import (
    encode_json,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb

_JSON_FIELDS = ("content",)
# content is required (NOT NULL in DDL) so the default never triggers,
# but row_to_dict needs the key present in the defaults dict to know
# we want JSON-decoding for that column.
_JSON_DEFAULTS: dict[str, Any] = {"content": []}


class AgentMessagesRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, message: AgentMessage) -> None:
        self.conn.execute(
            """
            INSERT INTO agent_messages(id, session_id, role, content, ts)
            VALUES (?, ?, ?, ?::JSON, ?)
            """,
            [
                message.id,
                message.session_id,
                message.role.value,
                encode_json(message.content),
                message.ts,
            ],
        )

    def list_by_session(
        self,
        session_id: str,
        *,
        include_superseded: bool = False,
    ) -> list[AgentMessage]:
        """Return messages oldest-first. By default skips rows that
        were rolled into an auto-compact summary; pass
        `include_superseded=True` to inspect the full archive."""
        if include_superseded:
            cur = self.conn.execute(
                """
                SELECT * FROM agent_messages
                WHERE session_id = ?
                ORDER BY ts, id
                """,
                [session_id],
            )
        else:
            cur = self.conn.execute(
                """
                SELECT * FROM agent_messages
                WHERE session_id = ? AND superseded_at IS NULL
                ORDER BY ts, id
                """,
                [session_id],
            )
        rows = cur.fetchall()
        return [
            AgentMessage.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS))
            for r in rows
        ]

    def count_by_session(self, session_id: str) -> int:
        cur = self.conn.execute(
            "SELECT COUNT(*) FROM agent_messages WHERE session_id = ?",
            [session_id],
        )
        row = cur.fetchone()
        return int(row[0]) if row else 0

    def mark_superseded(self, message_ids: list[str]) -> None:
        """Mark a batch of messages as compacted into a summary.
        Idempotent — only sets the timestamp where it was previously
        NULL so re-running the same compact won't shift recorded times."""
        if not message_ids:
            return
        from datetime import UTC, datetime

        ts = datetime.now(tz=UTC)
        placeholders = ", ".join("?" for _ in message_ids)
        self.conn.execute(
            f"""
            UPDATE agent_messages
               SET superseded_at = ?
             WHERE id IN ({placeholders})
               AND superseded_at IS NULL
            """,  # noqa: S608
            [ts, *message_ids],
        )
