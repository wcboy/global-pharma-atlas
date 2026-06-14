from __future__ import annotations

from bot050.llm.schemas import (
    AlignmentHint,
    ExtractedEntity,
    ExtractedGroup,
    ExtractedIssue,
    ExtractedRelation,
    ExtractionResult,
)
from bot050.persistence.types import IssueStatus, Severity

_SEVERITY_RANK = {
    Severity.LOW: 0,
    Severity.MEDIUM: 1,
    Severity.HIGH: 2,
    Severity.CRITICAL: 3,
}


def reduce_extractions(parts: list[ExtractionResult]) -> ExtractionResult:
    """Reduce chunk-level extraction results before alignment."""
    if not parts:
        return ExtractionResult()

    return ExtractionResult(
        entities=_reduce_entities(parts),
        relations=_reduce_relations(parts),
        groups=_reduce_groups(parts),
        issues=_reduce_issues(parts),
        chunk_meta=[meta for part in parts for meta in part.chunk_meta],
        raw_llm_responses=[response for part in parts for response in part.raw_llm_responses],
    )


def _reduce_entities(parts: list[ExtractionResult]) -> list[ExtractedEntity]:
    merged: dict[str, ExtractedEntity] = {}
    for part in parts:
        for entity in part.entities:
            existing = merged.get(entity.label)
            if existing is None:
                merged[entity.label] = entity.model_copy(
                    deep=True,
                    update={
                        "aliases": _stable_union([], entity.aliases),
                        "attributes": dict(entity.attributes),
                        "description_short": _description_or_none(entity.description_short),
                    },
                )
                continue

            merged[entity.label] = existing.model_copy(
                update={
                    "aliases": _stable_union(existing.aliases, entity.aliases),
                    "attributes": {**existing.attributes, **entity.attributes},
                    "description_short": _longest_text(
                        existing.description_short, entity.description_short
                    ),
                    "alignment": _highest_confidence(existing.alignment, entity.alignment),
                }
            )
    return list(merged.values())


def _reduce_relations(parts: list[ExtractionResult]) -> list[ExtractedRelation]:
    merged: dict[tuple[str, str, str], ExtractedRelation] = {}
    for part in parts:
        for relation in part.relations:
            key = (relation.src_label, relation.dst_label, relation.label)
            existing = merged.get(key)
            if existing is None:
                merged[key] = relation.model_copy(
                    deep=True,
                    update={
                        "attributes": dict(relation.attributes),
                        "description_short": _description_or_none(relation.description_short),
                        "description_detailed": _description_or_none(
                            relation.description_detailed
                        ),
                    },
                )
                continue

            merged[key] = existing.model_copy(
                update={
                    "attributes": {**existing.attributes, **relation.attributes},
                    "description_short": _longest_text(
                        existing.description_short, relation.description_short
                    ),
                    "description_detailed": _longest_text(
                        existing.description_detailed, relation.description_detailed
                    ),
                    "alignment": _highest_confidence(existing.alignment, relation.alignment),
                }
            )
    return list(merged.values())


def _reduce_groups(parts: list[ExtractionResult]) -> list[ExtractedGroup]:
    merged: dict[str, ExtractedGroup] = {}
    for part in parts:
        for group in part.groups:
            existing = merged.get(group.label)
            if existing is None:
                merged[group.label] = group.model_copy(
                    deep=True,
                    update={
                        "member_labels": _stable_union([], group.member_labels),
                        "description": _description_or_none(group.description),
                    },
                )
                continue

            merged[group.label] = existing.model_copy(
                update={
                    "member_labels": _stable_union(existing.member_labels, group.member_labels),
                    "description": _longest_text(existing.description, group.description),
                    "alignment": _highest_confidence(existing.alignment, group.alignment),
                }
            )
    return list(merged.values())


def _reduce_issues(parts: list[ExtractionResult]) -> list[ExtractedIssue]:
    merged: dict[str, ExtractedIssue] = {}
    for part in parts:
        for issue in part.issues:
            existing = merged.get(issue.label)
            if existing is None:
                merged[issue.label] = issue.model_copy(
                    deep=True,
                    update={
                        "anchored_entity_labels": _stable_union(
                            [], issue.anchored_entity_labels
                        ),
                        "anchored_relation_labels": _stable_union(
                            [], issue.anchored_relation_labels
                        ),
                        "description": _description_or_none(issue.description),
                    },
                )
                continue

            merged[issue.label] = existing.model_copy(
                update={
                    "severity": _max_severity(existing.severity, issue.severity),
                    "anchored_entity_labels": _stable_union(
                        existing.anchored_entity_labels, issue.anchored_entity_labels
                    ),
                    "anchored_relation_labels": _stable_union(
                        existing.anchored_relation_labels, issue.anchored_relation_labels
                    ),
                    "description": _longest_text(existing.description, issue.description),
                    "status": _first_non_open(existing.status, issue.status),
                    "resolution_notes": _join_resolution_notes(
                        existing.resolution_notes, issue.resolution_notes
                    ),
                }
            )
    return list(merged.values())


def _stable_union(first: list[str] | None, second: list[str] | None) -> list[str]:
    return list(dict.fromkeys([*(first or []), *(second or [])]))


def _description_or_none(value: str | None) -> str | None:
    return value if value else None


def _longest_text(first: str | None, second: str | None) -> str | None:
    first_text = first or ""
    second_text = second or ""
    if len(second_text) > len(first_text):
        return _description_or_none(second)
    return _description_or_none(first)


def _highest_confidence(first: AlignmentHint, second: AlignmentHint) -> AlignmentHint:
    if second.confidence > first.confidence:
        return second
    return first


def _max_severity(first: Severity, second: Severity) -> Severity:
    if _SEVERITY_RANK[second] > _SEVERITY_RANK[first]:
        return second
    return first


def _first_non_open(first: IssueStatus, second: IssueStatus) -> IssueStatus:
    if first != IssueStatus.OPEN:
        return first
    if second != IssueStatus.OPEN:
        return second
    return IssueStatus.OPEN


def _join_resolution_notes(first: str | None, second: str | None) -> str | None:
    notes = [note for note in (first, second) if note is not None]
    if not notes:
        return None
    return "\n---\n".join(notes)
