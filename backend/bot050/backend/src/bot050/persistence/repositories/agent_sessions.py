"""AgentSessionsRepo — chat-with-graph conversation lifecycle."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bot050.persistence.models import AgentSession
from bot050.persistence.repositories.base import (
    NotFoundError,
    encode_json,
    now,
    row_to_dict,
)

if TYPE_CHECKING:
    import duckdb

_JSON_FIELDS = ("settings", "attributes", "extra")
_JSON_DEFAULTS: dict[str, Any] = {"settings": {}, "attributes": {}, "extra": {}}


class AgentSessionsRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn

    def insert(self, session: AgentSession) -> None:
        self.conn.execute(
            """
            INSERT INTO agent_sessions(
              id, scene_id, title, settings, schema_version,
              attributes, extra, deleted_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?::JSON, ?, ?::JSON, ?::JSON, ?, ?, ?)
            """,
            [
                session.id,
                session.scene_id,
                session.title,
                encode_json(session.settings),
                session.schema_version,
                encode_json(session.attributes),
                encode_json(session.extra),
                session.deleted_at,
                session.created_at,
                session.updated_at,
            ],
        )

    def get(self, session_id: str) -> AgentSession:
        cur = self.conn.execute("SELECT * FROM agent_sessions WHERE id = ?", [session_id])
        row = cur.fetchone()
        if not row:
            raise NotFoundError(f"agent_session {session_id!r} not found")
        return AgentSession.model_validate(row_to_dict(cur, row, _JSON_FIELDS, _JSON_DEFAULTS))

    def list_by_scene(self, scene_id: str) -> list[AgentSession]:
        cur = self.conn.execute(
            """
            SELECT * FROM agent_sessions
            WHERE scene_id = ? AND deleted_at IS NULL
            ORDER BY created_at DESC
            """,
            [scene_id],
        )
        rows = cur.fetchall()
        return [
            AgentSession.model_validate(row_to_dict(cur, r, _JSON_FIELDS, _JSON_DEFAULTS))
            for r in rows
        ]

    def update_title(self, session_id: str, title: str) -> None:
        self.conn.execute(
            "UPDATE agent_sessions SET title = ?, updated_at = ? WHERE id = ?",
            [title, now(), session_id],
        )

    def update_settings(self, session_id: str, settings: dict[str, Any]) -> None:
        self.conn.execute(
            "UPDATE agent_sessions SET settings = ?::JSON, updated_at = ? WHERE id = ?",
            [encode_json(settings), now(), session_id],
        )

    def record_turn_usage(self, session_id: str, *, input_tokens: int, output_tokens: int) -> None:
        """Persist token usage from one completed gateway turn.

        - last_turn_input_tokens is SET (not added) — each GLM turn
          re-sends the full history, so input_tokens already reflects
          the current context size. Summing it would triple-count.
        - cumulative_output_tokens is added — output is fresh per turn
          and useful as a billing/cost metric.

        Negative values are clamped to zero (defensive — the gateway
        shouldn't ever return them, but a misbehaving provider must
        never decrement state to nonsense)."""
        # SQL column is still named `cumulative_input_tokens` (DuckDB
        # blocks ALTER on tables with incoming FKs); the model exposes
        # it as `last_turn_input_tokens` via Pydantic alias. Semantic
        # is SET, not ADD — see model docstring.
        self.conn.execute(
            """
            UPDATE agent_sessions
               SET cumulative_input_tokens  = ?,
                   cumulative_output_tokens = cumulative_output_tokens + ?,
                   updated_at = ?
             WHERE id = ?
            """,
            [max(0, input_tokens), max(0, output_tokens), now(), session_id],
        )

    def soft_delete(self, session_id: str) -> None:
        self.conn.execute(
            "UPDATE agent_sessions SET deleted_at = ?, updated_at = ? WHERE id = ?",
            [now(), now(), session_id],
        )
