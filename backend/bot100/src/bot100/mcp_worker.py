"""
BOT100 MCP Worker — In-process background task executor with real-time push.

Runs as a daemon thread inside the MCP server process. Claims tasks tagged
target_bot='MCP' from the EventQueue and executes them through HarnessRuntime.

Features:
  - Configurable pool (2-4 worker threads, set via MCP_WORKER_THREADS env)
  - Per-action concurrency limiter (prevents resource conflicts)
  - Progress push via two channels:
      1. MCP notifications over stdio (primary — for IDE clients)
      2. SSE HTTP sidecar on localhost (secondary — for dashboards/external tools)
  - Graceful shutdown via daemon thread semantics

Architecture:
    ┌────────────┐    submit     ┌──────────┐   claim    ┌───────────┐
    │ IDE / MCP  │ ──────────▶  │EventQueue│ ◀───────── │ MCPWorker │
    │  Client    │   task_id    │ (SQLite) │  ticket    │  (Thread) │
    └────────────┘              └──────────┘            └─────┬─────┘
         ▲                                                    │
         │  notifications/progress                            │ execute
         │ ◀──────────────────────────────────────────────────│
         │                                              ┌─────▼─────┐
         │                                              │  Harness  │
         │                                              │  Runtime  │
         │                                              └───────────┘
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

logger = logging.getLogger("BOT100_MCPWorker")

# Per-action concurrency defaults.
# Actions not listed here default to _DEFAULT_ACTION_CONCURRENCY.
_ACTION_CONCURRENCY_LIMITS: dict[str, int] = {
    "scrape_policy": 1,      # Single scraper to avoid IP ban
    "scrape_web": 1,         # Same reason
    "broadcast_findings": 1, # External side-effects, serialize
    "circuit_breaker_escalate": 1,
    "parse_pdf": 2,          # CPU-bound but safe to parallelize
    "run_its_analysis": 1,   # Heavy computation, serialize
    "agent_query": 2,        # LLM calls can overlap safely
}
_DEFAULT_ACTION_CONCURRENCY = 2


# ---------------------------------------------------------------------------
#  Per-Action Concurrency Limiter (Conflict-Wait Mechanism)
# ---------------------------------------------------------------------------

class ActionLimiter:
    """
    Controls maximum concurrent executions per action type.

    When a worker wants to execute an action, it calls acquire(action).
    If the action's concurrency slot is full, acquire() blocks until a
    slot opens (via release()). This prevents resource conflicts like
    multiple scrapers hitting the same site or multiple broadcasts
    firing simultaneously.
    """

    def __init__(self, limits: dict[str, int] | None = None):
        self._limits = dict(_ACTION_CONCURRENCY_LIMITS)
        if limits:
            self._limits.update(limits)
        self._semaphores: dict[str, threading.Semaphore] = {}
        self._lock = threading.Lock()

    def _get_semaphore(self, action: str) -> threading.Semaphore:
        """Lazily create a semaphore for the given action."""
        with self._lock:
            if action not in self._semaphores:
                limit = self._limits.get(action, _DEFAULT_ACTION_CONCURRENCY)
                self._semaphores[action] = threading.Semaphore(limit)
            return self._semaphores[action]

    def acquire(self, action: str, timeout: float = 120.0) -> bool:
        """
        Acquire an execution slot for the given action.
        Blocks up to `timeout` seconds. Returns True if acquired.
        """
        sem = self._get_semaphore(action)
        acquired = sem.acquire(timeout=timeout)
        if not acquired:
            logger.warning(
                f"ActionLimiter: timeout waiting for slot on '{action}' "
                f"(limit={self._limits.get(action, _DEFAULT_ACTION_CONCURRENCY)})"
            )
        return acquired

    def release(self, action: str) -> None:
        """Release an execution slot for the given action."""
        sem = self._get_semaphore(action)
        sem.release()


# ---------------------------------------------------------------------------
#  SSE Sidecar (Optional Real-Time Push for Non-MCP Clients)
# ---------------------------------------------------------------------------

class ProgressSSEServer:
    """
    Lightweight Server-Sent Events HTTP server for real-time progress push.

    Runs on 127.0.0.1:{port} and serves /events endpoint. Clients subscribe
    via HTTP GET and receive task progress events as SSE streams.

    This is a secondary push channel (primary is MCP notifications over stdio).
    Useful for browser dashboards or external monitoring tools.

    Thread-safe: broadcast() can be called from any worker thread.
    """

    def __init__(self, port: int = 8765):
        self._port = port
        self._clients: list[queue.Queue] = []
        self._clients_lock = threading.Lock()
        self._server: Any | None = None
        self._thread: threading.Thread | None = None
        self._enabled = False

    def start(self) -> bool:
        """Start the SSE server in a background thread. Returns True on success."""
        try:
            import http.server
            import socketserver

            parent = self

            class _SSEHandler(http.server.BaseHTTPRequestHandler):
                """Handles SSE connections and health checks."""

                def do_GET(self):
                    if self.path == "/events":
                        self._handle_sse()
                    elif self.path == "/health":
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.end_headers()
                        data = json.dumps({
                            "status": "ok",
                            "subscribers": len(parent._clients),
                        })
                        self.wfile.write(data.encode())
                    else:
                        self.send_error(404)

                def _handle_sse(self):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()

                    client_q: queue.Queue = queue.Queue(maxsize=100)
                    parent._register_client(client_q)

                    try:
                        # Send initial heartbeat
                        self.wfile.write(b": connected\n\n")
                        self.wfile.flush()

                        while True:
                            try:
                                event = client_q.get(timeout=15)
                            except queue.Empty:
                                # Send keepalive comment every 15s
                                self.wfile.write(b": keepalive\n\n")
                                self.wfile.flush()
                                continue

                            if event is None:
                                break  # Shutdown signal

                            sse_line = (
                                f"event: {event['type']}\n"
                                f"data: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
                            )
                            self.wfile.write(sse_line.encode("utf-8"))
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    finally:
                        parent._unregister_client(client_q)

                def log_message(self, format, *args):
                    pass  # Suppress request logging

            class _ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
                daemon_threads = True
                allow_reuse_address = True

            self._server = _ThreadedHTTPServer(("127.0.0.1", self._port), _SSEHandler)
            self._thread = threading.Thread(
                target=self._server.serve_forever,
                daemon=True,
                name="SSE_Server",
            )
            self._thread.start()
            self._enabled = True
            logger.info(f"SSE sidecar started on http://127.0.0.1:{self._port}/events")
            return True

        except OSError as e:
            logger.warning(f"SSE sidecar failed to start on port {self._port}: {e}")
            return False

    def _register_client(self, q: queue.Queue) -> None:
        with self._clients_lock:
            self._clients.append(q)
        logger.debug(f"SSE client connected (total: {len(self._clients)})")

    def _unregister_client(self, q: queue.Queue) -> None:
        with self._clients_lock:
            try:
                self._clients.remove(q)
            except ValueError:
                pass
        logger.debug(f"SSE client disconnected (total: {len(self._clients)})")

    def broadcast(self, event_type: str, data: dict[str, Any]) -> None:
        """Push an event to all connected SSE clients. Thread-safe, non-blocking."""
        if not self._enabled:
            return
        event = {"type": event_type, "data": data}
        with self._clients_lock:
            dead_clients = []
            for q in self._clients:
                try:
                    q.put_nowait(event)
                except queue.Full:
                    dead_clients.append(q)
            # Remove unresponsive clients
            for q in dead_clients:
                try:
                    self._clients.remove(q)
                except ValueError:
                    pass

    def shutdown(self) -> None:
        """Gracefully stop the SSE server."""
        if self._server:
            # Signal all clients to disconnect
            with self._clients_lock:
                for q in self._clients:
                    try:
                        q.put_nowait(None)
                    except queue.Full:
                        pass
            self._server.shutdown()
            self._enabled = False
            logger.info("SSE sidecar stopped")


# ---------------------------------------------------------------------------
#  MCP Worker Thread
# ---------------------------------------------------------------------------

class MCPWorker(threading.Thread):
    """
    In-process worker that claims tasks from EventQueue and executes
    them through HarnessRuntime, pushing progress to both MCP clients
    (via stdio notifications) and SSE subscribers.

    Lifecycle:
        worker = MCPWorker(queue, runtime, notify_fn)
        worker.start()   # daemon thread, auto-stops when main thread exits
        worker.stop()     # explicit graceful shutdown
    """

    # Claim loop timeout — how long to block waiting for a new task
    CLAIM_TIMEOUT = 2.0

    def __init__(
        self,
        event_queue,
        runtime,
        notify_callback: Callable[[str, dict], None] | None = None,
        max_workers: int = 2,
        sse_port: int = 8765,
        enable_sse: bool = True,
    ):
        """
        Args:
            event_queue: EventQueue instance for claiming/completing tasks.
            runtime: HarnessRuntime instance for executing actions.
            notify_callback: Callable(method, params) to send MCP notifications
                             over stdio. If None, MCP push is disabled.
            max_workers: Max concurrent worker threads (2-4 recommended).
            sse_port: Port for optional SSE HTTP server.
            enable_sse: Whether to start the SSE sidecar.
        """
        super().__init__(daemon=True, name="MCPWorker_Main")
        self._queue = event_queue
        self._runtime = runtime
        self._notify = notify_callback
        self._running = True
        self._limiter = ActionLimiter()

        # Worker thread pool
        self._max_workers = min(max(max_workers, 1), 8)  # Clamp to [1, 8]
        self._pool = ThreadPoolExecutor(
            max_workers=self._max_workers,
            thread_name_prefix="mcp_task",
        )

        # SSE sidecar
        self._sse = ProgressSSEServer(port=sse_port)
        self._enable_sse = enable_sse

        logger.info(
            f"MCPWorker initialized: workers={self._max_workers}, "
            f"sse={'enabled' if enable_sse else 'disabled'}"
        )

    def run(self) -> None:
        """Main claim loop — runs until stop() is called."""
        if self._enable_sse:
            self._sse.start()

        logger.info("MCPWorker claim loop started")

        # Recover any stale MCP tasks from previous crash
        recovered = self._queue.recover_stale("MCP", max_age_seconds=300)
        if recovered:
            logger.info(f"MCPWorker recovered {recovered} stale task(s)")

        while self._running:
            try:
                ticket = self._queue.claim(
                    "MCP",
                    worker_id="mcp_main",
                    timeout=self.CLAIM_TIMEOUT,
                )
                if ticket is not None:
                    self._pool.submit(self._process_ticket, ticket)
            except Exception as e:
                logger.error(f"MCPWorker claim error: {e}", exc_info=True)
                time.sleep(1)  # Backoff on unexpected errors

        # Cleanup
        self._pool.shutdown(wait=True, cancel_futures=True)
        self._sse.shutdown()
        logger.info("MCPWorker stopped")

    def stop(self) -> None:
        """Request graceful shutdown."""
        self._running = False

    def _process_ticket(self, ticket: dict[str, Any]) -> None:
        """
        Execute a single ticket through HarnessRuntime with progress tracking.

        Flow:
            1. Acquire action concurrency slot (conflict-wait)
            2. Push 'started' progress
            3. Execute via HarnessRuntime
            4. Push 'completed'/'failed' progress
            5. Release concurrency slot
        """
        tid = ticket["id"]
        action = ticket["action"]
        params = ticket.get("params", {})

        logger.info(f"[{tid}] Processing: action={action}")

        # Step 1: Conflict-wait — acquire action slot
        self._push_progress(tid, action, 0, "waiting_for_slot")
        if not self._limiter.acquire(action, timeout=120):
            error_msg = f"Timeout waiting for action slot: {action}"
            self._queue.fail(tid, error_msg)
            self._push_progress(tid, action, -1, "slot_timeout", error=error_msg)
            return

        try:
            # Step 2: Starting
            self._push_progress(tid, action, 5, "executing")
            self._queue.update_progress(tid, {
                "percent": 5,
                "current_step": "initializing",
                "started_at": time.time(),
            })

            # Step 3: Resolve dynamic context (if available)
            injected_context = ""
            context_trace: list[str] = []

            if hasattr(self._runtime, "context_router") and self._runtime.context_router:
                try:
                    ctx = self._runtime.context_router.resolve(action, params)
                    injected_context = ctx.get("payload", "")
                    context_trace = ctx.get("trace", [])
                    self._push_progress(
                        tid, action, 10,
                        f"context_loaded ({len(injected_context)} chars)",
                    )
                except Exception as e:
                    logger.warning(f"[{tid}] Context router failed: {e}")

            # Step 4: Execute via HarnessRuntime
            self._push_progress(tid, action, 15, "harness_executing")
            self._queue.update_progress(tid, {
                "percent": 15,
                "current_step": f"executing {action}",
            })

            response = self._runtime.execute(
                ticket_id=tid,
                action=action,
                payload=params,
                injected_context=injected_context,
                context_trace=context_trace,
            )

            # Step 5: Process result
            if response.final_status in ("success", "partial"):
                output: dict[str, Any] = {}
                tool_results = []
                for r in response.results:
                    tool_results.append({
                        "tool": r.tool_name,
                        "status": r.status,
                        "duration_ms": r.duration_ms,
                        "output_preview": (
                            json.dumps(r.output, ensure_ascii=False)[:500]
                            if r.output else None
                        ),
                        "error": r.error,
                    })
                    if r.status == "success" and r.output:
                        output = r.output  # Use last successful output

                output["_harness"] = {
                    "executor": response.executor_used,
                    "session_id": response.session_id,
                    "final_status": response.final_status,
                    "tool_count": len(response.results),
                    "tool_results": tool_results,
                }

                self._queue.complete(tid, output)
                self._push_progress(tid, action, 100, "completed")
                logger.info(
                    f"[{tid}] Completed: status={response.final_status}, "
                    f"tools={len(response.results)}"
                )
            else:
                error_msg = response.system_error or ""
                if not error_msg and response.results:
                    error_msg = response.results[-1].error or "Unknown error"
                self._queue.fail(tid, error_msg)
                self._push_progress(tid, action, -1, "failed", error=error_msg)
                logger.error(f"[{tid}] Failed: {error_msg}")

        except Exception as e:
            logger.error(f"[{tid}] Unhandled error: {e}", exc_info=True)
            self._queue.fail(tid, str(e))
            self._push_progress(tid, action, -1, "error", error=str(e))
        finally:
            self._limiter.release(action)

    def _push_progress(
        self,
        task_id: str,
        action: str,
        percent: int,
        stage: str,
        error: str | None = None,
    ) -> None:
        """
        Push progress update to both MCP (stdio) and SSE channels.

        Args:
            task_id: The ticket ID.
            action: The action being executed.
            percent: Progress percentage (0-100, or -1 for failure).
            stage: Human-readable stage description.
            error: Error message (only for failure states).
        """
        progress_data = {
            "task_id": task_id,
            "action": action,
            "percent": percent,
            "stage": stage,
            "timestamp": time.time(),
        }
        if error:
            progress_data["error"] = error

        # Channel 1: MCP notifications (primary)
        if self._notify:
            try:
                self._notify("notifications/progress", {
                    "progressToken": f"task_{task_id}",
                    "progress": max(percent, 0),
                    "total": 100,
                    "message": f"[{action}] {stage}",
                })
            except Exception as e:
                logger.debug(f"MCP notification failed: {e}")

        # Channel 2: SSE sidecar (secondary)
        self._sse.broadcast("task_progress", progress_data)

        # Channel 3: Update EventQueue progress column (for polling)
        if percent >= 0:
            try:
                self._queue.update_progress(task_id, {
                    "percent": percent,
                    "stage": stage,
                    "timestamp": time.time(),
                })
            except Exception:
                pass  # Non-critical
