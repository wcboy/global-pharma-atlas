"""User accounts stored in the registry DuckDB (not per-user graph DB)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import duckdb


@dataclass(frozen=True)
class UserRecord:
    id: str
    username: str
    password_hash: str
    llm_provider: str
    glm_base_url: str | None
    glm_api_key: str | None
    mimo_base_url: str | None
    mimo_api_key: str | None


class UsersRepo:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self._conn = conn

    def get_by_username(self, username: str) -> UserRecord | None:
        row = self._conn.execute(
            """
            SELECT id, username, password_hash, COALESCE(llm_provider, 'glm'),
                   glm_base_url, glm_api_key, mimo_base_url, mimo_api_key
            FROM users WHERE username = ?
            """,
            [username],
        ).fetchone()
        if row is None:
            return None
        return UserRecord(
            id=str(row[0]),
            username=str(row[1]),
            password_hash=str(row[2]),
            llm_provider=str(row[3]),
            glm_base_url=row[4],
            glm_api_key=row[5],
            mimo_base_url=row[6],
            mimo_api_key=row[7],
        )

    def get_by_id(self, user_id: str) -> UserRecord | None:
        row = self._conn.execute(
            """
            SELECT id, username, password_hash, COALESCE(llm_provider, 'glm'),
                   glm_base_url, glm_api_key, mimo_base_url, mimo_api_key
            FROM users WHERE id = ?
            """,
            [user_id],
        ).fetchone()
        if row is None:
            return None
        return UserRecord(
            id=str(row[0]),
            username=str(row[1]),
            password_hash=str(row[2]),
            llm_provider=str(row[3]),
            glm_base_url=row[4],
            glm_api_key=row[5],
            mimo_base_url=row[6],
            mimo_api_key=row[7],
        )

    def insert(
        self,
        *,
        user_id: str,
        username: str,
        password_hash: str,
    ) -> None:
        ts = datetime.now(tz=UTC)
        self._conn.execute(
            """
            INSERT INTO users (id, username, password_hash, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [user_id, username, password_hash, ts, ts],
        )

    def update_llm_profile(
        self,
        user_id: str,
        *,
        llm_provider: str | None = None,
        glm_base_url: str | None = None,
        glm_api_key: str | None = None,
        mimo_base_url: str | None = None,
        mimo_api_key: str | None = None,
    ) -> None:
        u = self.get_by_id(user_id)
        if u is None:
            return
        eff_p = llm_provider if llm_provider is not None else u.llm_provider
        g_url = u.glm_base_url
        g_key = u.glm_api_key
        m_url = u.mimo_base_url
        m_key = u.mimo_api_key
        if glm_base_url is not None:
            g_url = glm_base_url or None
        if glm_api_key is not None:
            g_key = glm_api_key or None
        if mimo_base_url is not None:
            m_url = mimo_base_url or None
        if mimo_api_key is not None:
            m_key = mimo_api_key or None
        ts = datetime.now(tz=UTC)
        self._conn.execute(
            """
            UPDATE users SET
              llm_provider = ?,
              glm_base_url = ?,
              glm_api_key = ?,
              mimo_base_url = ?,
              mimo_api_key = ?,
              updated_at = ?
            WHERE id = ?
            """,
            [eff_p, g_url, g_key, m_url, m_key, ts, user_id],
        )

    def row_to_public(self, u: UserRecord) -> dict[str, Any]:
        def mask(v: str | None) -> bool:
            return bool(v and str(v).strip())

        return {
            "id": u.id,
            "username": u.username,
            "llm_provider": u.llm_provider,
            "glm_configured": mask(u.glm_api_key),
            "mimo_configured": mask(u.mimo_api_key),
        }
