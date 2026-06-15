#!/usr/bin/env python3
"""
nano_specter Milestone Tracker
===============================

Tracks execution milestones for nano_specter verification.

Milestone Types:
- batch_complete: E2 finished a batch of provinces
- stage_complete: Any expert finished a stage
- deliverable_generated: A key output file was created
- knowledge_updated: New learning was added to knowledge/
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

logger = logging.getLogger("nanospecter")


class MilestoneType(Enum):
    """Types of milestones."""
    BATCH_COMPLETE = "batch_complete"
    STAGE_COMPLETE = "stage_complete"
    DELIVERABLE_GENERATED = "deliverable_generated"
    KNOWLEDGE_UPDATED = "knowledge_updated"
    CHECKPOINT = "checkpoint"
    CUSTOM = "custom"


class MilestoneStatus(Enum):
    """Status of a milestone."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    VERIFIED = "verified"


@dataclass
class Milestone:
    """
    Represents a single milestone in task execution.

    Attributes:
        id: Unique milestone identifier (e.g., "S1-M1", "batch-1-complete")
        milestone_type: Type of milestone
        stage_id: Associated stage (e.g., "S1_SCRAPING")
        description: Human-readable description
        status: Current status
        created_at: Creation timestamp
        completed_at: Completion timestamp (if completed)
        metadata: Additional metadata
        verification_result: Result of verification (if verified)
    """
    id: str
    milestone_type: MilestoneType
    stage_id: str
    description: str = ""
    status: MilestoneStatus = MilestoneStatus.PENDING
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    completed_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    verification_result: dict[str, Any] | None = None

    def __repr__(self) -> str:
        return f"Milestone({self.id}, {self.status.value}, {self.milestone_type.value})"

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "id": self.id,
            "type": self.milestone_type.value,
            "stage_id": self.stage_id,
            "description": self.description,
            "status": self.status.value,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "metadata": self.metadata,
            "verification_result": self.verification_result,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Milestone:
        """Create from dictionary."""
        return cls(
            id=data["id"],
            milestone_type=MilestoneType(data["type"]),
            stage_id=data["stage_id"],
            description=data.get("description", ""),
            status=MilestoneStatus(data.get("status", "pending")),
            created_at=data.get("created_at", datetime.now(UTC).isoformat()),
            completed_at=data.get("completed_at"),
            metadata=data.get("metadata", {}),
            verification_result=data.get("verification_result"),
        )


class MilestoneTracker:
    """
    Tracks execution milestones for nano_specter verification.

    This class manages the lifecycle of milestones, from registration
    through completion and verification.

    Example:
        >>> tracker = MilestoneTracker("/path/to/project")
        >>> tracker.register_milestone(Milestone(
        ...     id="S1-M1",
        ...     milestone_type=MilestoneType.CHECKPOINT,
        ...     stage_id="S1_SCRAPING",
        ...     description="Batch 1 started"
        ... ))
        >>> pending = tracker.get_pending_verifications()
        >>> tracker.mark_verified("S1-M1", {"status": "PASS", "suspicion_delta": 0})
    """

    def __init__(self, project_path: str, state_file: str = ".milestone_state.json"):
        """
        Initialize milestone tracker.

        Args:
            project_path: Path to the project directory
            state_file: Name of the state file (default: .milestone_state.json)
        """
        self.project_path = Path(project_path)
        self.state_file = self.project_path / state_file
        self.milestones: dict[str, Milestone] = {}
        self.verification_queue: list[str] = []

        # Load existing state
        self._load_state()

    def _load_state(self) -> None:
        """Load milestone state from file."""
        if self.state_file.exists():
            try:
                data = json.loads(self.state_file.read_text(encoding="utf-8"))
                for m_data in data.get("milestones", []):
                    milestone = Milestone.from_dict(m_data)
                    self.milestones[milestone.id] = milestone
                self.verification_queue = data.get("verification_queue", [])
                logger.debug(f"Loaded {len(self.milestones)} milestones from state")
            except Exception as e:
                logger.warning(f"Failed to load milestone state: {e}")

    def _save_state(self) -> None:
        """Save milestone state to file."""
        try:
            data = {
                "milestones": [m.to_dict() for m in self.milestones.values()],
                "verification_queue": self.verification_queue,
                "updated_at": datetime.now(UTC).isoformat(),
            }
            self.state_file.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8"
            )
        except Exception as e:
            logger.error(f"Failed to save milestone state: {e}")

    def register_milestone(self, milestone: Milestone) -> None:
        """
        Register a milestone for tracking.

        Args:
            milestone: Milestone to register
        """
        if milestone.id in self.milestones:
            logger.warning(f"Milestone {milestone.id} already exists, updating")

        self.milestones[milestone.id] = milestone

        # Add to verification queue if needed
        if milestone.status == MilestoneStatus.COMPLETED:
            self.verification_queue.append(milestone.id)

        self._save_state()
        logger.info(f"[MilestoneTracker] Registered: {milestone.id} ({milestone.milestone_type.value})")

    def get_milestone(self, milestone_id: str) -> Milestone | None:
        """
        Get a milestone by ID.

        Args:
            milestone_id: Milestone identifier

        Returns:
            Milestone if found, None otherwise
        """
        return self.milestones.get(milestone_id)

    def get_pending_verifications(self) -> list[Milestone]:
        """
        Get milestones that need verification.

        Returns:
            List of milestones pending verification
        """
        pending = []
        for mid in self.verification_queue:
            if mid in self.milestones:
                m = self.milestones[mid]
                if m.status == MilestoneStatus.COMPLETED:
                    pending.append(m)
        return pending

    def mark_verified(
        self,
        milestone_id: str,
        result: dict[str, Any],
        suspicion_delta: int = 0,
    ) -> bool:
        """
        Mark milestone as verified with result.

        Args:
            milestone_id: Milestone identifier
            result: Verification result dict
            suspicion_delta: Change in suspicion level

        Returns:
            True if successful, False if milestone not found
        """
        if milestone_id not in self.milestones:
            logger.warning(f"Milestone {milestone_id} not found")
            return False

        milestone = self.milestones[milestone_id]
        milestone.status = MilestoneStatus.VERIFIED
        milestone.verification_result = {
            **result,
            "verified_at": datetime.now(UTC).isoformat(),
            "suspicion_delta": suspicion_delta,
        }

        # Remove from verification queue
        if milestone_id in self.verification_queue:
            self.verification_queue.remove(milestone_id)

        self._save_state()
        logger.info(f"[MilestoneTracker] Verified: {milestone_id}")
        return True

    def mark_failed(
        self,
        milestone_id: str,
        reason: str,
    ) -> bool:
        """
        Mark milestone as failed.

        Args:
            milestone_id: Milestone identifier
            reason: Failure reason

        Returns:
            True if successful, False if milestone not found
        """
        if milestone_id not in self.milestones:
            return False

        milestone = self.milestones[milestone_id]
        milestone.status = MilestoneStatus.FAILED
        milestone.verification_result = {
            "status": "FAIL",
            "reason": reason,
            "failed_at": datetime.now(UTC).isoformat(),
        }

        # Remove from verification queue
        if milestone_id in self.verification_queue:
            self.verification_queue.remove(milestone_id)

        self._save_state()
        logger.warning(f"[MilestoneTracker] Failed: {milestone_id} - {reason}")
        return True

    def update_status(
        self,
        milestone_id: str,
        status: MilestoneStatus,
    ) -> bool:
        """
        Update milestone status.

        Args:
            milestone_id: Milestone identifier
            status: New status

        Returns:
            True if successful, False if milestone not found
        """
        if milestone_id not in self.milestones:
            return False

        milestone = self.milestones[milestone_id]
        old_status = milestone.status
        milestone.status = status

        if status == MilestoneStatus.COMPLETED:
            milestone.completed_at = datetime.now(UTC).isoformat()
            self.verification_queue.append(milestone_id)

        self._save_state()
        logger.debug(f"[MilestoneTracker] Status: {milestone_id} {old_status.value} → {status.value}")
        return True

    def get_milestones_by_stage(self, stage_id: str) -> list[Milestone]:
        """
        Get all milestones for a stage.

        Args:
            stage_id: Stage identifier

        Returns:
            List of milestones for the stage
        """
        return [
            m for m in self.milestones.values()
            if m.stage_id == stage_id
        ]

    def get_milestones_by_type(self, milestone_type: MilestoneType) -> list[Milestone]:
        """
        Get all milestones of a specific type.

        Args:
            milestone_type: Type of milestone

        Returns:
            List of milestones of that type
        """
        return [
            m for m in self.milestones.values()
            if m.milestone_type == milestone_type
        ]

    def get_progress_report(self) -> str:
        """
        Generate a progress report.

        Returns:
            Markdown-formatted progress report
        """
        lines = [
            "# Milestone Progress Report",
            "",
            f"**Total Milestones**: {len(self.milestones)}",
            f"**Pending Verification**: {len(self.get_pending_verifications())}",
            "",
            "## Status Summary",
            "",
        ]

        status_counts = {}
        for m in self.milestones.values():
            status_counts[m.status.value] = status_counts.get(m.status.value, 0) + 1

        for status, count in sorted(status_counts.items()):
            lines.append(f"- {status}: {count}")

        lines.extend([
            "",
            "## Recent Milestones",
            "",
        ])

        # Show last 10 milestones
        recent = sorted(
            self.milestones.values(),
            key=lambda m: m.created_at,
            reverse=True
        )[:10]

        for m in recent:
            icon = {
                MilestoneStatus.PENDING: "⏳",
                MilestoneStatus.IN_PROGRESS: "🔄",
                MilestoneStatus.COMPLETED: "✅",
                MilestoneStatus.FAILED: "❌",
                MilestoneStatus.VERIFIED: "✔️",
            }.get(m.status, "❓")
            lines.append(f"- {icon} {m.id}: {m.description or m.milestone_type.value}")

        return "\n".join(lines)

    def clear_completed(self) -> int:
        """
        Remove completed and verified milestones.

        Returns:
            Number of milestones removed
        """
        to_remove = [
            mid for mid, m in self.milestones.items()
            if m.status in (MilestoneStatus.VERIFIED, MilestoneStatus.FAILED)
        ]

        for mid in to_remove:
            del self.milestones[mid]

        self._save_state()
        logger.info(f"[MilestoneTracker] Cleared {len(to_remove)} completed milestones")
        return len(to_remove)


# Convenience functions for creating common milestones

def create_batch_milestone(batch_id: int, provinces: list[str]) -> Milestone:
    """Create a batch completion milestone."""
    return Milestone(
        id=f"batch-{batch_id}-complete",
        milestone_type=MilestoneType.BATCH_COMPLETE,
        stage_id="S1_SCRAPING",
        description=f"Batch {batch_id} completed ({len(provinces)} provinces)",
        metadata={"batch_id": batch_id, "provinces": provinces},
    )


def create_stage_milestone(stage_id: str, deliverables: list[str]) -> Milestone:
    """Create a stage completion milestone."""
    return Milestone(
        id=f"{stage_id}-complete",
        milestone_type=MilestoneType.STAGE_COMPLETE,
        stage_id=stage_id,
        description=f"Stage {stage_id} completed",
        metadata={"deliverables": deliverables},
    )


def create_deliverable_milestone(
    stage_id: str,
    file_path: str,
    description: str = "",
) -> Milestone:
    """Create a deliverable generation milestone."""
    return Milestone(
        id=f"deliverable-{Path(file_path).stem}",
        milestone_type=MilestoneType.DELIVERABLE_GENERATED,
        stage_id=stage_id,
        description=description or f"Generated: {file_path}",
        metadata={"file_path": file_path},
    )
