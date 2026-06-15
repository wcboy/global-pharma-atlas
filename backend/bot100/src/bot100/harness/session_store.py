"""
BOT100 Harness — SessionStore

Persists execution traces as JSON files in data/sessions/.
Pattern extracted from claw-code's session_store + transcript compaction.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime
from uuid import uuid4

from .models import SessionRecord, SessionStep

logger = logging.getLogger("BOT100_SessionStore")


class SessionStore:
    """
    Lifecycle:
        store = SessionStore(data_dir)
        session = store.begin("ticket_123", "scrape_policy", "rule_based")
        store.record_step(session.session_id, "scrape_policy", {...}, {...}, "success", 1200)
        store.end(session.session_id, "success")
        # Later:
        record = store.load(session.session_id)
    """

    # Keep at most this many session files; older ones are archived/deleted.
    MAX_SESSIONS = 500
    # Sessions older than this (seconds) are eligible for cleanup.
    MAX_AGE_SECONDS = 7 * 24 * 3600  # 7 days

    def __init__(self, data_dir: str):
        self._sessions_dir = os.path.join(data_dir, "sessions")
        self._archive_dir = os.path.join(data_dir, "sessions", "_archive")
        os.makedirs(self._sessions_dir, exist_ok=True)
        self._active: dict[str, SessionRecord] = {}
        # Run cleanup on startup (non-blocking best-effort)
        self._cleanup_old_sessions()

    def begin(self, ticket_id: str, action: str, executor_used: str) -> SessionRecord:
        """Start tracking a new execution session."""
        session_id = uuid4().hex[:12]
        record = SessionRecord(
            session_id=session_id,
            ticket_id=ticket_id,
            action=action,
            executor_used=executor_used,
            started_at=datetime.now().isoformat(),
        )
        self._active[session_id] = record
        logger.debug(f"Session started: {session_id} for ticket={ticket_id} action={action}")
        return record

    def record_step(
        self,
        session_id: str,
        tool_name: str,
        input_payload: dict,
        output: dict,
        status: str,
        duration_ms: int = 0,
        error: str | None = None,
    ) -> None:
        """Append a tool execution step to an active session."""
        record = self._active.get(session_id)
        if record is None:
            logger.warning(f"record_step called for unknown session: {session_id}")
            return
        record.steps.append(SessionStep(
            tool_name=tool_name,
            input_payload=input_payload,
            output=output,
            status=status,
            duration_ms=duration_ms,
            error=error,
        ))

    def end(self, session_id: str, final_status: str) -> str | None:
        """
        Close a session and persist to disk.
        Returns the file path, or None if session not found.
        """
        record = self._active.pop(session_id, None)
        if record is None:
            logger.warning(f"end() called for unknown session: {session_id}")
            return None

        record.final_status = final_status
        record.ended_at = datetime.now().isoformat()
        return self._persist(record)

    def load(self, session_id: str) -> SessionRecord | None:
        """Load a persisted session from disk."""
        # Check active first
        if session_id in self._active:
            return self._active[session_id]

        path = os.path.join(self._sessions_dir, f"{session_id}.json")
        if not os.path.exists(path):
            return None

        with open(path, encoding="utf-8") as f:
            data = json.load(f)

        return SessionRecord(
            session_id=data["session_id"],
            ticket_id=data["ticket_id"],
            action=data["action"],
            executor_used=data["executor_used"],
            steps=[
                SessionStep(**step) for step in data.get("steps", [])
            ],
            final_status=data.get("final_status", "unknown"),
            started_at=data.get("started_at", ""),
            ended_at=data.get("ended_at", ""),
        )

    def list_recent(self, limit: int = 20) -> list[dict]:
        """List recent session files by modification time."""
        files = []
        for fname in os.listdir(self._sessions_dir):
            if not fname.endswith(".json"):
                continue
            fpath = os.path.join(self._sessions_dir, fname)
            files.append((fpath, os.path.getmtime(fpath)))
        files.sort(key=lambda x: x[1], reverse=True)

        summaries = []
        for fpath, _mtime in files[:limit]:
            try:
                with open(fpath, encoding="utf-8") as f:
                    data = json.load(f)
                summaries.append({
                    "session_id": data["session_id"],
                    "ticket_id": data["ticket_id"],
                    "action": data["action"],
                    "final_status": data.get("final_status"),
                    "step_count": len(data.get("steps", [])),
                    "ended_at": data.get("ended_at"),
                })
            except Exception:
                continue
        return summaries

    def _persist(self, record: SessionRecord) -> str:
        """Write session record to JSON file."""
        path = os.path.join(self._sessions_dir, f"{record.session_id}.json")
        data = {
            "session_id": record.session_id,
            "ticket_id": record.ticket_id,
            "action": record.action,
            "executor_used": record.executor_used,
            "final_status": record.final_status,
            "started_at": record.started_at,
            "ended_at": record.ended_at,
            "steps": [
                {
                    "tool_name": s.tool_name,
                    "input_payload": s.input_payload,
                    "output": s.output,
                    "status": s.status,
                    "duration_ms": s.duration_ms,
                    "error": s.error,
                }
                for s in record.steps
            ],
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        logger.info(f"Session persisted: {path}")
        return path

    def _cleanup_old_sessions(self) -> None:
        """
        Archive sessions older than MAX_AGE_SECONDS or when count > MAX_SESSIONS.
        Moves old files to _archive/ subdirectory. Best-effort, never raises.
        """
        try:
            files = []
            for fname in os.listdir(self._sessions_dir):
                if not fname.endswith(".json"):
                    continue
                fpath = os.path.join(self._sessions_dir, fname)
                if os.path.isfile(fpath):
                    files.append((fpath, fname, os.path.getmtime(fpath)))

            if len(files) <= self.MAX_SESSIONS:
                return

            # Sort oldest first
            files.sort(key=lambda x: x[2])
            now = time.time()
            archived = 0

            os.makedirs(self._archive_dir, exist_ok=True)

            # Archive files that exceed count limit or age threshold
            excess = len(files) - self.MAX_SESSIONS
            for fpath, fname, mtime in files:
                if archived >= excess and (now - mtime) <= self.MAX_AGE_SECONDS:
                    break
                try:
                    dest = os.path.join(self._archive_dir, fname)
                    os.rename(fpath, dest)
                    archived += 1
                except OSError:
                    continue

            if archived:
                logger.info(f"Session cleanup: archived {archived} old session(s)")
        except Exception as e:
            logger.debug(f"Session cleanup skipped: {e}")
