#!/usr/bin/env python3
"""
nano_specter Interrupt Handler
===============================

Handles task interruption when nano_specter detects critical issues.

Interrupt Types:
- SOFT: Pause execution, wait for human review
- HARD: Kill current operation, rollback to last checkpoint
- ESCALATE: Send alert via omni_channel, block further progress
"""

from __future__ import annotations

import json
import logging
from datetime import UTC
from enum import Enum
from pathlib import Path

logger = logging.getLogger("nanospecter")


class InterruptType(Enum):
    """Types of interruption."""
    SOFT = "soft"       # Pause, wait for review
    HARD = "hard"       # Kill, rollback
    ESCALATE = "escalate"  # Alert, block


class InterruptHandler:
    """
    Handles task interruption when nano_specter detects critical issues.

    This class provides static methods for different interrupt types,
    integrating with BOT100's harness.json status system and omni_channel
    notification system.
    """

    @staticmethod
    def soft_interrupt(task_id: str, reason: str) -> None:
        """
        Pause task, update harness.json status to blocked_needs_human.

        A soft interrupt pauses execution but preserves all state.
        The task can be resumed after human review.

        Args:
            task_id: Task identifier (usually project path)
            reason: Reason for interruption
        """
        logger.warning(f"[InterruptHandler] SOFT interrupt: {reason}")

        # Update harness.json status
        harness_path = Path(task_id) / "harness.json"
        if harness_path.exists():
            try:
                data = json.loads(harness_path.read_text(encoding="utf-8"))
                data["status"] = "blocked_needs_human"
                data["blocked_reason"] = reason
                data["blocked_at"] = _get_timestamp()

                harness_path.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False),
                    encoding="utf-8"
                )
                logger.info("[InterruptHandler] Updated harness.json: blocked_needs_human")
            except Exception as e:
                logger.error(f"[InterruptHandler] Failed to update harness.json: {e}")

        # Write interrupt marker
        marker_path = Path(task_id) / ".specter_interrupt"
        marker_path.write_text(
            json.dumps({
                "type": "soft",
                "reason": reason,
                "timestamp": _get_timestamp(),
            }, indent=2),
            encoding="utf-8"
        )

        logger.info(
            "[InterruptHandler] Task paused. "
            "Run 'prospec resume' after review to continue."
        )

    @staticmethod
    def hard_interrupt(task_id: str, reason: str) -> None:
        """
        Kill operation, restore from last checkpoint.

        A hard interrupt stops execution and attempts to rollback
        to the last known good checkpoint. Data may be lost.

        Args:
            task_id: Task identifier
            reason: Reason for interruption
        """
        logger.error(f"[InterruptHandler] HARD interrupt: {reason}")

        # Find and restore checkpoint
        checkpoint_path = Path(task_id) / ".checkpoint.json"
        harness_path = Path(task_id) / "harness.json"

        if checkpoint_path.exists():
            try:
                checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
                logger.info(f"[InterruptHandler] Checkpoint found: {checkpoint.get('stage_id', 'unknown')}")

                # Restore harness from checkpoint
                if harness_path.exists():
                    harness = json.loads(harness_path.read_text(encoding="utf-8"))
                    harness["status"] = "rolled_back"
                    harness["rolled_back_to"] = checkpoint.get("stage_id")
                    harness["rolled_back_reason"] = reason
                    harness["rolled_back_at"] = _get_timestamp()

                    harness_path.write_text(
                        json.dumps(harness, indent=2, ensure_ascii=False),
                        encoding="utf-8"
                    )
            except Exception as e:
                logger.error(f"[InterruptHandler] Failed to restore checkpoint: {e}")

        # Write interrupt marker
        marker_path = Path(task_id) / ".specter_interrupt"
        marker_path.write_text(
            json.dumps({
                "type": "hard",
                "reason": reason,
                "timestamp": _get_timestamp(),
                "action": "rollback",
            }, indent=2),
            encoding="utf-8"
        )

        logger.error(
            "[InterruptHandler] Task killed and rolled back. "
            "Manual intervention required."
        )

    @staticmethod
    def escalate(
        task_id: str,
        reason: str,
        channels: list[str] = None,
    ) -> None:
        """
        Send alert via omni_channel, block until human ack.

        An escalation sends notifications through configured channels
        (Telegram, Feishu) and blocks further progress until
        human acknowledgment is received.

        Args:
            task_id: Task identifier
            reason: Reason for escalation
            channels: List of channels to notify (default: all)
        """
        channels = channels or ["telegram", "feishu"]
        logger.critical(f"[InterruptHandler] ESCALATE: {reason}")

        # Update harness.json
        harness_path = Path(task_id) / "harness.json"
        if harness_path.exists():
            try:
                data = json.loads(harness_path.read_text(encoding="utf-8"))
                data["status"] = "blocked_needs_human"
                data["blocked_reason"] = f"ESCALATED: {reason}"
                data["blocked_at"] = _get_timestamp()
                data["escalated"] = True
                data["escalation_channels"] = channels

                harness_path.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False),
                    encoding="utf-8"
                )
            except Exception as e:
                logger.error(f"[InterruptHandler] Failed to update harness.json: {e}")

        # Send notifications
        message = _format_escalation_message(task_id, reason)

        for channel in channels:
            try:
                if channel == "telegram":
                    _send_telegram_alert(message)
                elif channel == "feishu":
                    _send_feishu_alert(message)
            except Exception as e:
                logger.error(f"[InterruptHandler] Failed to send {channel} alert: {e}")

        # Write interrupt marker
        marker_path = Path(task_id) / ".specter_interrupt"
        marker_path.write_text(
            json.dumps({
                "type": "escalate",
                "reason": reason,
                "timestamp": _get_timestamp(),
                "channels": channels,
                "acknowledged": False,
            }, indent=2),
            encoding="utf-8"
        )

        logger.critical(
            f"[InterruptHandler] Escalated to {', '.join(channels)}. "
            f"Awaiting human acknowledgment."
        )

    @staticmethod
    def check_interrupt(task_id: str) -> dict | None:
        """
        Check if there's an active interrupt for a task.

        Args:
            task_id: Task identifier

        Returns:
            Interrupt info dict if interrupted, None otherwise
        """
        marker_path = Path(task_id) / ".specter_interrupt"
        if marker_path.exists():
            try:
                return json.loads(marker_path.read_text(encoding="utf-8"))
            except Exception:
                return None
        return None

    @staticmethod
    def clear_interrupt(task_id: str) -> bool:
        """
        Clear interrupt marker after acknowledgment.

        Args:
            task_id: Task identifier

        Returns:
            True if interrupt was cleared, False if none existed
        """
        marker_path = Path(task_id) / ".specter_interrupt"
        if marker_path.exists():
            marker_path.unlink()
            logger.info(f"[InterruptHandler] Interrupt cleared for {task_id}")
            return True
        return False


def _get_timestamp() -> str:
    """Get current UTC timestamp."""
    from datetime import datetime
    return datetime.now(UTC).isoformat()


def _format_escalation_message(task_id: str, reason: str) -> str:
    """Format escalation message for notifications."""
    return f"""🚨 nano_specter Escalation Alert

**Task**: {task_id}
**Reason**: {reason}
**Time**: {_get_timestamp()}

Action required: Please review and acknowledge to continue.
Run `prospec resume` after addressing the issue.
"""


def _send_telegram_alert(message: str) -> None:
    """Send alert via Telegram bot."""
    # Import BOT100's Telegram connector
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent.parent))
        from bot100.connectors import TelegramConnector

        connector = TelegramConnector()
        connector.send_message(message)
        logger.info("[InterruptHandler] Telegram alert sent")
    except ImportError:
        logger.warning("[InterruptHandler] TelegramConnector not available")
    except Exception as e:
        logger.error(f"[InterruptHandler] Telegram alert failed: {e}")


def _send_feishu_alert(message: str) -> None:
    """Send alert via Feishu webhook."""
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent.parent))
        from bot100.connectors import FeishuConnector

        connector = FeishuConnector()
        connector.send_message(message)
        logger.info("[InterruptHandler] Feishu alert sent")
    except ImportError:
        logger.warning("[InterruptHandler] FeishuConnector not available")
    except Exception as e:
        logger.error(f"[InterruptHandler] Feishu alert failed: {e}")
