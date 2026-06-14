"""Public API for the alignment package."""

from bot050.alignment.entity_aligner import EntityAligner
from bot050.alignment.issue_aligner import IssueAligner
from bot050.alignment.relation_aligner import RelationAligner
from bot050.alignment.service import AlignmentService
from bot050.alignment.summary import compute_summary
from bot050.alignment.types import (
    AlignedEntity,
    AlignedExtractionResult,
    AlignedIssue,
    AlignedRelation,
    AlignmentDecision,
    AlignmentSummary,
    MatchKind,
)

__all__ = [
    "AlignedEntity",
    "AlignedExtractionResult",
    "AlignedIssue",
    "AlignedRelation",
    "AlignmentDecision",
    "AlignmentService",
    "AlignmentSummary",
    "EntityAligner",
    "IssueAligner",
    "MatchKind",
    "RelationAligner",
    "compute_summary",
]
