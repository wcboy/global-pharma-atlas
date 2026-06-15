"""
BOT100 Event Queue — SQLite WAL-backed event-driven task queue.

Replaces 10-second file-system polling with:
  - SQLite WAL for concurrent reads/writes (no file-move races)
  - Transaction-based atomic claim (SELECT+UPDATE in one tx)
  - threading.Event for sub-millisecond in-process notification
  - File bridge for backward-compatible external submissions
  - Built-in archival, metrics, and stale recovery

Usage:
    queue = EventQueue(db_path="data/queue.db")
    tid = queue.enqueue("scrape_policy", {"url": "..."})
    ticket = queue.claim("BOT100", timeout=5.0)
    queue.complete(ticket["id"], {"status": "ok"})
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from datetime import datetime
from typing import Any
from uuid import uuid4

logger = logging.getLogger("BOT100_EventQueue")


# ---------------------------------------------------------------------------
#  SQLite Event Queue
# ---------------------------------------------------------------------------

class EventQueue:
    """
    SQLite WAL-backed queue with in-process push notification.

    Producers call enqueue() → row inserted + threading.Event set.
    Consumers call claim() → blocks until a ticket is available or timeout.
    """

    def __init__(self, db_path: str):
        self._db_path = db_path
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._conn = self._init_db()
        self._closed = False

    def _init_db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS tickets (
                id          TEXT PRIMARY KEY,
                target_bot  TEXT NOT NULL,
                action      TEXT NOT NULL,
                params      TEXT NOT NULL DEFAULT '{}',
                status      TEXT NOT NULL DEFAULT 'pending',
                priority    INTEGER DEFAULT 0,
                created_at  TEXT NOT NULL,
                claimed_at  TEXT,
                completed_at TEXT,
                output      TEXT,
                error       TEXT,
                worker_id   TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_pending
                ON tickets(status, target_bot, priority DESC, created_at);
        """)
        conn.commit()

        # v4.1 schema migration: progress tracking column
        try:
            conn.execute("SELECT progress FROM tickets LIMIT 0")
        except sqlite3.OperationalError:
            conn.execute("ALTER TABLE tickets ADD COLUMN progress TEXT DEFAULT '{}'")
            conn.commit()
            logger.info("Schema migrated: added 'progress' column to tickets")

        return conn

    # ------------------------------------------------------------------
    #  Producer API
    # ------------------------------------------------------------------

    def enqueue(
        self,
        action: str,
        params: dict[str, Any],
        target_bot: str = "BOT100",
        priority: int = 0,
        ticket_id: str = "",
    ) -> str:
        """Insert a new ticket. Returns ticket_id. Wakes any waiting consumer."""
        tid = ticket_id or uuid4().hex[:12]
        now = datetime.now().isoformat()
        with self._lock:
            self._conn.execute(
                "INSERT INTO tickets (id, target_bot, action, params, status, priority, created_at) "
                "VALUES (?, ?, ?, ?, 'pending', ?, ?)",
                (tid, target_bot, action, json.dumps(params, ensure_ascii=False), priority, now),
            )
            self._conn.commit()
        logger.debug(f"Enqueued [{tid}] action={action} priority={priority}")
        self._event.set()  # Wake consumer immediately
        return tid

    # ------------------------------------------------------------------
    #  Consumer API
    # ------------------------------------------------------------------

    def claim(
        self,
        bot_id: str,
        worker_id: str = "",
        timeout: float = 5.0,
    ) -> dict[str, Any] | None:
        """
        Block up to `timeout` seconds waiting for a pending ticket.
        Returns a dict with ticket fields, or None on timeout.
        Claim is atomic — no two workers can claim the same ticket.
        """
        wid = worker_id or f"w_{threading.current_thread().name}"
        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:
            ticket = self._try_claim(bot_id, wid)
            if ticket is not None:
                return ticket
            remaining = deadline - time.monotonic()
            if remaining > 0:
                self._event.wait(timeout=min(remaining, 0.2))
                self._event.clear()

        return None

    def _try_claim(self, bot_id: str, worker_id: str) -> dict[str, Any] | None:
        """Attempt to atomically claim one pending ticket."""
        with self._lock:
            row = self._conn.execute(
                "SELECT id FROM tickets "
                "WHERE status='pending' AND target_bot=? "
                "ORDER BY priority DESC, created_at "
                "LIMIT 1",
                (bot_id,),
            ).fetchone()
            if row is None:
                return None
            tid = row["id"]
            now = datetime.now().isoformat()
            self._conn.execute(
                "UPDATE tickets SET status='running', claimed_at=?, worker_id=? WHERE id=?",
                (now, worker_id, tid),
            )
            self._conn.commit()
            # Re-read after UPDATE to get the authoritative state
            claimed = self._conn.execute(
                "SELECT * FROM tickets WHERE id=?", (tid,),
            ).fetchone()
        ticket = dict(claimed)
        ticket["params"] = json.loads(ticket["params"]) if ticket["params"] else {}
        logger.info(f"Claimed [{tid}] action={ticket['action']} → {worker_id}")
        return ticket

    def complete(self, ticket_id: str, output: dict[str, Any]) -> None:
        """Mark a ticket as done with output."""
        with self._lock:
            self._conn.execute(
                "UPDATE tickets SET status='done', completed_at=?, output=? WHERE id=?",
                (datetime.now().isoformat(), json.dumps(output, ensure_ascii=False), ticket_id),
            )
            self._conn.commit()
        logger.info(f"Completed [{ticket_id}]")

    def fail(self, ticket_id: str, error: str) -> None:
        """Mark a ticket as failed with error."""
        with self._lock:
            self._conn.execute(
                "UPDATE tickets SET status='failed', completed_at=?, error=? WHERE id=?",
                (datetime.now().isoformat(), error, ticket_id),
            )
            self._conn.commit()
        logger.info(f"Failed [{ticket_id}]: {error[:80]}")

    # ------------------------------------------------------------------
    #  Maintenance
    # ------------------------------------------------------------------

    def recover_stale(self, bot_id: str, max_age_seconds: int = 300) -> int:
        """Move stale 'running' tickets (claimed > max_age_seconds ago) back to pending."""
        cutoff = datetime.fromtimestamp(time.time() - max_age_seconds).isoformat()
        with self._lock:
            cur = self._conn.execute(
                "UPDATE tickets SET status='pending', worker_id=NULL, claimed_at=NULL "
                "WHERE status='running' AND target_bot=? AND claimed_at < ?",
                (bot_id, cutoff),
            )
            self._conn.commit()
            count = cur.rowcount
        if count:
            logger.info(f"Recovered {count} stale ticket(s) for {bot_id}")
            self._event.set()
        return count

    def archive_old(self, max_age_days: int = 30) -> int:
        """Delete completed/failed tickets older than max_age_days."""
        cutoff = datetime.fromtimestamp(time.time() - max_age_days * 86400).isoformat()
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM tickets WHERE status IN ('done', 'failed') AND completed_at < ?",
                (cutoff,),
            )
            self._conn.commit()
            return cur.rowcount

    def metrics(self) -> dict[str, int]:
        """Return ticket counts by status."""
        with self._lock:
            counts = {}
            for status in ("pending", "running", "done", "failed"):
                row = self._conn.execute(
                    "SELECT COUNT(*) FROM tickets WHERE status=?", (status,),
                ).fetchone()
                counts[status] = row[0]
            return counts

    def pending_count(self, bot_id: str = "BOT100") -> int:
        """Quick check: how many pending tickets for this bot."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM tickets WHERE status='pending' AND target_bot=?",
                (bot_id,),
            ).fetchone()
            return row[0]

    def get_result(self, ticket_id: str) -> dict[str, Any] | None:
        """Retrieve a ticket's current state (for callers waiting on results)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tickets WHERE id=?", (ticket_id,),
            ).fetchone()
        if row is None:
            return None
        d = dict(row)
        for field in ("params", "output", "progress"):
            if d.get(field):
                try:
                    d[field] = json.loads(d[field])
                except (json.JSONDecodeError, TypeError):
                    pass
        return d

    # ------------------------------------------------------------------
    #  Task Lifecycle (v4.1 — IDE-driven control)
    # ------------------------------------------------------------------

    def cancel(self, ticket_id: str) -> bool:
        """
        Cancel a pending ticket. Only tickets in 'pending' status can be cancelled.
        Returns True if the ticket was successfully cancelled.
        """
        with self._lock:
            cur = self._conn.execute(
                "UPDATE tickets SET status='cancelled', completed_at=? "
                "WHERE id=? AND status='pending'",
                (datetime.now().isoformat(), ticket_id),
            )
            self._conn.commit()
            cancelled = cur.rowcount > 0
        if cancelled:
            logger.info(f"Cancelled [{ticket_id}]")
        else:
            logger.warning(f"Cancel failed [{ticket_id}]: not pending or not found")
        return cancelled

    def list_by_status(
        self,
        status: str = "",
        target_bot: str = "",
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """
        List tickets filtered by status and/or target_bot.
        Returns newest first. Pass empty status for all statuses.
        """
        with self._lock:
            query = "SELECT * FROM tickets WHERE 1=1"
            params: list[Any] = []
            if status:
                query += " AND status=?"
                params.append(status)
            if target_bot:
                query += " AND target_bot=?"
                params.append(target_bot)
            query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])
            rows = self._conn.execute(query, params).fetchall()

        results = []
        for row in rows:
            d = dict(row)
            for field in ("params", "output", "progress"):
                if d.get(field):
                    try:
                        d[field] = json.loads(d[field])
                    except (json.JSONDecodeError, TypeError):
                        pass
            results.append(d)
        return results

    def update_progress(self, ticket_id: str, progress: dict[str, Any]) -> None:
        """
        Update structured progress metadata for a running ticket.

        Expected progress format:
            {"percent": 45, "current_step": "scraping page 3/10",
             "steps_completed": [...], "steps_remaining": [...]}
        """
        with self._lock:
            self._conn.execute(
                "UPDATE tickets SET progress=? WHERE id=? AND status='running'",
                (json.dumps(progress, ensure_ascii=False), ticket_id),
            )
            self._conn.commit()

    def get_active_action_counts(self) -> dict[str, int]:
        """
        Count running tickets grouped by action type.
        Used by MCPWorker for per-action concurrency gating (conflict-wait).
        """
        with self._lock:
            rows = self._conn.execute(
                "SELECT action, COUNT(*) as cnt FROM tickets "
                "WHERE status='running' GROUP BY action"
            ).fetchall()
        return {row["action"]: row["cnt"] for row in rows}

    def close(self) -> None:
        if not self._closed:
            self._conn.close()
            self._closed = True

    def __del__(self):
        self.close()


# ---------------------------------------------------------------------------
#  File Bridge — Backward-compatible file→SQLite ingestion
# ---------------------------------------------------------------------------

class FileBridge(threading.Thread):
    """
    Watches the legacy file-based pending/ directory and ingests tickets
    into the EventQueue. Runs as a daemon thread.

    This allows external tools (Claude Code, other bots) that create JSON
    files in /tmp/BOT100_Tasks/pending/ to continue working seamlessly.
    """

    def __init__(
        self,
        queue: EventQueue,
        watch_dir: str,
        poll_interval: float = 0.5,
    ):
        super().__init__(daemon=True, name="FileBridge")
        self.queue = queue
        self.watch_dir = watch_dir
        self._poll_interval = poll_interval
        self._running = True
        os.makedirs(watch_dir, exist_ok=True)

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        logger.info(f"FileBridge watching: {self.watch_dir} (every {self._poll_interval}s)")
        while self._running:
            try:
                self._scan_once()
            except Exception as e:
                logger.error(f"FileBridge error: {e}", exc_info=True)
            time.sleep(self._poll_interval)

    def _scan_once(self) -> None:
        if not os.path.exists(self.watch_dir):
            return
        for fname in os.listdir(self.watch_dir):
            if not fname.endswith(".json"):
                continue
            fpath = os.path.join(self.watch_dir, fname)
            try:
                with open(fpath, encoding="utf-8") as f:
                    ticket = json.load(f)

                action = ticket.get("action", "")
                params = ticket.get("params", {})
                target = ticket.get("target_bot", "BOT100")
                tid = ticket.get("task_id", "")

                if action:
                    self.queue.enqueue(
                        action=action,
                        params=params,
                        target_bot=target,
                        ticket_id=tid,
                    )
                    logger.info(f"FileBridge ingested: {fname} → [{tid or 'auto'}] action={action}")

                # Remove file after successful ingestion
                os.remove(fpath)
            except Exception as e:
                logger.warning(f"FileBridge skip {fname}: {e}")


# ---------------------------------------------------------------------------
#  Event-Driven Consumer Base
# ---------------------------------------------------------------------------

class EventDrivenConsumer:
    """
    Replacement for TicketConsumer with event-driven architecture.

    Instead of polling files every 10s, uses SQLite EventQueue + threading.Event
    for sub-200ms latency. File submissions are bridged automatically.

    Subclass and implement process_ticket(action, params) -> dict.
    """

    def __init__(
        self,
        bot_id: str = "BOT100",
        db_path: str = "",
        claim_timeout: float = 5.0,
        legacy_watch_dir: str = "",
    ):
        self.bot_id = bot_id
        self._claim_timeout = claim_timeout
        self._running = True

        # Derive default paths
        import tempfile
        if not db_path:
            db_path = os.path.join(
                os.environ.get("BOT100_QUEUE_DIR", os.path.join(tempfile.gettempdir(), "BOT100_Tasks")),
                "queue.db",
            )
        if not legacy_watch_dir:
            legacy_watch_dir = os.path.join(
                os.environ.get("BOT100_QUEUE_DIR", os.path.join(tempfile.gettempdir(), "BOT100_Tasks")),
                "pending",
            )

        self.queue = EventQueue(db_path)
        self._bridge = FileBridge(self.queue, legacy_watch_dir)

        # Graceful shutdown
        import signal
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, self._handle_shutdown)
        signal.signal(signal.SIGINT, self._handle_shutdown)

    def _handle_shutdown(self, signum, frame):
        import signal as _sig
        sig_name = _sig.Signals(signum).name
        logger.info(f"[{self.bot_id}] Received {sig_name}, shutting down...")
        self._running = False
        self._bridge.stop()

    def process_ticket(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        """Override in subclass. Execute the action and return output dict."""
        raise NotImplementedError

    def run_loop(self) -> None:
        """Main event-driven consumer loop."""
        logger.info(
            f"[{self.bot_id}] Event-driven consumer started "
            f"(SQLite: {self.queue._db_path})"
        )

        # Recover any stale tickets from previous crash
        recovered = self.queue.recover_stale(self.bot_id)
        if recovered:
            logger.info(f"Recovered {recovered} stale ticket(s)")

        # Archive old completed tickets
        archived = self.queue.archive_old(max_age_days=30)
        if archived:
            logger.info(f"Archived {archived} old ticket(s)")

        # Start file bridge for backward compatibility
        self._bridge.start()

        while self._running:
            ticket = self.queue.claim(
                self.bot_id,
                timeout=self._claim_timeout,
            )
            if ticket is None:
                continue  # Timeout — loop back and check _running

            tid = ticket["id"]
            action = ticket["action"]
            params = ticket["params"]

            logger.info(f"[{tid}] Processing action={action}")
            try:
                output = self.process_ticket(action, params)
                self.queue.complete(tid, output)
                logger.info(f"[{tid}] Completed successfully")
            except Exception as e:
                logger.error(f"[{tid}] Failed: {e}", exc_info=True)
                self.queue.fail(tid, str(e))

        # Cleanup
        self._bridge.stop()
        self.queue.close()
        logger.info(f"[{self.bot_id}] Consumer stopped cleanly.")
