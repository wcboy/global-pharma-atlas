"""
BOT100 Runtime Telemetry — Health metrics collector for MCP resource exposure.

Aggregates operational metrics from EventQueue, HarnessRuntime,
LLMProviderRegistry, and SessionStore into structured JSON payloads.
These payloads are exposed as MCP Resources, allowing IDE clients to
monitor agent health in real time.

Usage:
    telemetry = RuntimeTelemetry(runtime=runtime, event_queue=queue)
    overview = telemetry.overview()       # Full system snapshot
    queue_info = telemetry.queue_info()   # Queue utilization metrics
    provider_health = telemetry.providers()  # LLM provider health
    sessions = telemetry.recent_sessions()   # Recent execution traces
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime
from typing import Any

logger = logging.getLogger("BOT100_Telemetry")


class RuntimeTelemetry:
    """
    Non-intrusive metrics collector. All methods are read-only and safe to
    call from any thread. Returns plain dicts suitable for JSON serialization.
    """

    def __init__(
        self,
        runtime=None,
        event_queue=None,
        bot_root: str = "",
    ):
        self._runtime = runtime
        self._queue = event_queue
        self._bot_root = bot_root
        self._start_time = time.time()

    def overview(self) -> dict[str, Any]:
        """
        Full system health snapshot.

        Returns a dict with:
            - uptime_seconds: Time since telemetry was initialized.
            - runtime: HarnessRuntime status (tool count, LLM status).
            - queue: EventQueue metrics (pending/running/done/failed counts).
            - providers: LLM provider health summary.
            - disk: Data directory disk usage summary.
        """
        result: dict[str, Any] = {
            "timestamp": datetime.now().isoformat(),
            "uptime_seconds": int(time.time() - self._start_time),
        }

        # Runtime status
        if self._runtime:
            try:
                result["runtime"] = self._runtime.status()
            except Exception as e:
                result["runtime"] = {"error": str(e)}

        # Queue metrics
        if self._queue:
            try:
                result["queue"] = self._queue.metrics()
            except Exception as e:
                result["queue"] = {"error": str(e)}

        # Provider health
        result["providers"] = self.providers()

        # Disk usage
        result["disk"] = self._disk_usage()

        return result

    def queue_info(self) -> dict[str, Any]:
        """
        Detailed queue telemetry.

        Returns:
            - metrics: Counts by status.
            - active_actions: Currently running actions and their counts.
            - recent_completed: Last 5 completed tickets (summary only).
            - recent_failed: Last 5 failed tickets (with error strings).
        """
        if not self._queue:
            return {"error": "EventQueue not configured"}

        try:
            metrics = self._queue.metrics()
            active_counts = self._queue.get_active_action_counts()

            # Recent completed
            recent_done = self._queue.list_by_status(
                status="done", target_bot="MCP", limit=5
            )
            completed_summaries = [
                {
                    "id": t["id"],
                    "action": t["action"],
                    "completed_at": t.get("completed_at"),
                }
                for t in recent_done
            ]

            # Recent failed
            recent_failed = self._queue.list_by_status(
                status="failed", target_bot="MCP", limit=5
            )
            failed_summaries = [
                {
                    "id": t["id"],
                    "action": t["action"],
                    "error": t.get("error", "")[:200],
                    "completed_at": t.get("completed_at"),
                }
                for t in recent_failed
            ]

            return {
                "metrics": metrics,
                "active_actions": active_counts,
                "recent_completed": completed_summaries,
                "recent_failed": failed_summaries,
            }
        except Exception as e:
            logger.error(f"Queue telemetry error: {e}")
            return {"error": str(e)}

    def providers(self) -> dict[str, Any]:
        """
        LLM provider health status.

        Returns per-provider info including tag, model, and health metrics
        from the LLMProviderRegistry (if available).
        """
        if not self._runtime:
            return {"error": "Runtime not configured"}

        registry = getattr(self._runtime, "provider_registry", None)
        if not registry:
            return {"configured": False}

        try:
            providers_list = registry.list_providers()
            provider_details = []
            for p in providers_list:
                detail: dict[str, Any] = {
                    "tag": p.get("tag", "unknown"),
                    "model": p.get("model", "unknown"),
                    "priority": p.get("priority", 0),
                }
                # Include health stats if available
                health = p.get("health")
                if health:
                    detail["health"] = health
                provider_details.append(detail)

            primary = registry.primary
            return {
                "configured": True,
                "provider_count": registry.provider_count,
                "primary": f"{primary.tag}/{primary.model}" if primary else None,
                "providers": provider_details,
            }
        except Exception as e:
            return {"error": str(e)}

    def recent_sessions(self, limit: int = 20) -> list[dict[str, Any]]:
        """
        Return summaries of recent execution sessions from SessionStore.
        """
        if not self._runtime:
            return []

        session_store = getattr(self._runtime, "session_store", None)
        if not session_store:
            return []

        try:
            return session_store.list_recent(limit=limit)
        except Exception as e:
            logger.error(f"Session telemetry error: {e}")
            return [{"error": str(e)}]

    def _disk_usage(self) -> dict[str, Any]:
        """Summarize disk usage of key data directories."""
        if not self._bot_root:
            return {}

        usage: dict[str, Any] = {}
        for subdir in ("data", "memory", ".swarm"):
            dir_path = os.path.join(self._bot_root, subdir)
            if os.path.exists(dir_path):
                total_size = 0
                file_count = 0
                try:
                    for root, _dirs, files in os.walk(dir_path):
                        for f in files:
                            fpath = os.path.join(root, f)
                            try:
                                total_size += os.path.getsize(fpath)
                                file_count += 1
                            except OSError:
                                pass
                    usage[subdir] = {
                        "files": file_count,
                        "size_mb": round(total_size / (1024 * 1024), 2),
                    }
                except OSError:
                    usage[subdir] = {"error": "access denied"}
        return usage
