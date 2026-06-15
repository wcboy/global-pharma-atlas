"""
BOT100 Worker Daemon — v4.0 (Event-Driven Architecture)

Upgraded from file-system polling (v3.0) to SQLite WAL event queue:
  - Sub-200ms task latency (was 10s polling)
  - Atomic claim via SQL transactions (no file-move races)
  - File bridge maintains backward compatibility with external submissions
  - All execution still routed through HarnessRuntime dual-executor

Backward-compatible: external tools can still drop JSON in /tmp/BOT100_Tasks/pending/
and the FileBridge will ingest them into the SQLite queue automatically.
"""

import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any

# Repo root: .../BOT100/src/bot100/services/worker_daemon.py -> .../BOT100
_SERVICES_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.dirname(_SERVICES_DIR)
BOT_ROOT = os.path.dirname(os.path.dirname(_SRC_DIR))

sys.path.insert(0, os.path.join(BOT_ROOT, "src"))

from bot100.event_queue import EventDrivenConsumer
from bot100.harness.integration import build_runtime_with_context_router

logger = logging.getLogger("BOT100_Worker")
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setFormatter(logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    ))
    logger.addHandler(ch)


# ---------------------------------------------------------------------------
#  Actions that benefit from thread-pool isolation (IO-bound / long-running)
# ---------------------------------------------------------------------------

ASYNC_ACTIONS = frozenset({
    "scrape_policy",
    "scrape_web",
    "parse_pdf",
    "run_its_analysis",
    "prospec_resume",
})


# ---------------------------------------------------------------------------
#  Main Worker Daemon (Event-Driven)
# ---------------------------------------------------------------------------

class BOT100Daemon(EventDrivenConsumer):
    """
    v4.0 Daemon — Event-driven + HarnessRuntime.

    Changes from v3.0:
      - Inherits EventDrivenConsumer (SQLite queue) instead of TicketConsumer (file poll)
      - FileBridge auto-ingests legacy /tmp/BOT100_Tasks/pending/ submissions
      - claim() blocks on threading.Event, zero busy-wait
      - Thread pool for IO-bound actions unchanged
    """

    MAX_WORKERS = 2

    def __init__(self):
        # Event-driven queue with SQLite WAL
        db_path = os.path.join(BOT_ROOT, "data", "queue.db")
        super().__init__(bot_id="BOT100", db_path=db_path)

        # Build the fully wired runtime (loads .env, creates connectors, registers tools)
        self.runtime = build_runtime_with_context_router(bot_root=BOT_ROOT)

        # Thread pool for IO-bound tools
        self._executor = ThreadPoolExecutor(
            max_workers=self.MAX_WORKERS,
            thread_name_prefix="bot100_worker",
        )

    def process_ticket(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        """
        Route ticket through HarnessRuntime.

        1. Resolve context via ContextRouter
        2. Inject context into execution
        3. IO-bound actions → thread pool; others → inline
        4. Return result dict
        """
        ticket_id = params.get("_ticket_id", f"auto_{id(params)}")
        logger.info(f"[{ticket_id}] Processing action [{action}]")

        # 1. Resolve dynamic context
        ctx = self.runtime.context_router.resolve(action, params)
        logger.info(
            f"[{ticket_id}] Context Router: {ctx['loaded_chars']} chars, "
            f"traces: {', '.join(ctx['trace'])}"
        )

        injected_context = ctx["payload"]
        context_trace = ctx["trace"]

        # 2. Execute via Harness (thread pool for IO-bound, inline otherwise)
        if action in ASYNC_ACTIONS:
            future = self._executor.submit(
                self._execute_via_harness,
                ticket_id, action, params, injected_context, context_trace,
            )
            try:
                return future.result(timeout=600)
            except Exception as e:
                logger.error(f"[{ticket_id}] Async task [{action}] failed: {e}")
                raise
        else:
            return self._execute_via_harness(
                ticket_id, action, params, injected_context, context_trace,
            )

    def _execute_via_harness(
        self,
        ticket_id: str,
        action: str,
        params: dict[str, Any],
        injected_context: str,
        context_trace: list,
    ) -> dict[str, Any]:
        """
        Delegate to HarnessRuntime and convert HarnessResponse to output dict.
        """
        response = self.runtime.execute(
            ticket_id=ticket_id,
            action=action,
            payload=params,
            injected_context=injected_context,
            context_trace=context_trace,
        )

        if response.final_status == "success" and response.results:
            output = response.results[0].output
            output["_harness"] = {
                "executor": response.executor_used,
                "session_id": response.session_id,
                "tool_count": len(response.results),
            }
            return output
        elif response.final_status == "partial" and response.results:
            output = response.results[0].output
            output["_harness"] = {
                "executor": response.executor_used,
                "session_id": response.session_id,
                "status": "partial",
            }
            return output
        else:
            error_msg = response.system_error
            if not error_msg and response.results:
                error_msg = response.results[0].error
            raise RuntimeError(
                f"Harness execution failed for [{action}]: {error_msg}"
            )


# ---------------------------------------------------------------------------
#  Entry point
# ---------------------------------------------------------------------------

def run_consumer_loop():
    daemon = BOT100Daemon()
    status = daemon.runtime.status()
    tg = daemon.runtime.connectors["telegram"]
    feishu = daemon.runtime.connectors["feishu"]
    metrics = daemon.queue.metrics()

    logger.info("BOT100 Daemon v4.0 (Event-Driven Architecture) initialized")
    logger.info(f"  Queue:    SQLite WAL ({daemon.queue._db_path})")
    logger.info(f"  Pending:  {metrics.get('pending', 0)} ticket(s)")
    logger.info(f"  Tools:    {status['tools_registered']} registered")
    llm_info = f"ON ({status['llm_model']})" if status['llm_enabled'] else "OFF"
    logger.info(f"  LLM:      {llm_info}")
    logger.info(f"  Telegram: {'configured' if tg.token else 'NOT configured'}")
    logger.info(f"  Feishu:   {'configured' if feishu.webhook_url else 'NOT configured'}")
    logger.info(f"  Workers:  {daemon.MAX_WORKERS} threads")
    daemon.run_loop()


if __name__ == "__main__":
    logger.info("Starting BOT100 Omni-Channel Daemon v4.0...")
    run_consumer_loop()
