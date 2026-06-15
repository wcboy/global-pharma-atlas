"""
nano_specter — Built-in Verification Daemon for BOT100
=======================================================

A portable, expert-agnostic verification system that provides E5-like
supervision for all BOT100 experts with interrupt capability.

Key Features:
- Auto-activates when any expert is triggered
- Loads expert-specific criteria from knowledge/
- Tracks suspicion levels (0-15) with configurable thresholds
- Three-level interrupt: soft, hard, escalate
- Works on any machine with BOT100 installed (no external deps)

Usage:
    from bot100.nanospecter import NanoSpecter

    specter = NanoSpecter(expert_id="IEVBP", project_path="/path/to/project")
    result = specter.verify(milestone_id="S1-M1", mode="checkpoint")
    if result.should_interrupt:
        specter.interrupt(reason=result.failure_reason)
"""

from .core import NanoSpecter, VerificationResult
from .criteria_generator import generate_criteria_from_e5, generate_criteria_from_pipeline
from .interrupt_handler import InterruptHandler, InterruptType
from .milestone_tracker import Milestone, MilestoneTracker

__all__ = [
    "NanoSpecter",
    "VerificationResult",
    "InterruptHandler",
    "InterruptType",
    "MilestoneTracker",
    "Milestone",
    "generate_criteria_from_e5",
    "generate_criteria_from_pipeline",
]

__version__ = "1.0.0"
