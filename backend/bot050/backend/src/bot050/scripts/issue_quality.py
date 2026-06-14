"""Issue/solution quality gates for policy-graph post-processing.

The extractor can produce structurally valid issues that are still weak
research artifacts: missing remedies, duplicate rows, no source trail, or
content outside the scene scope. This module keeps those checks pure and
API-shape friendly so batch scripts can annotate rows without touching the
database schema.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

IssueDict = dict[str, Any]


class IssueQualityFlag(StrEnum):
    MISSING_SOLUTION = "missing_solution"
    ISSUE_MISSING_SOURCE = "issue_missing_source"
    SOLUTION_MISSING_SOURCE = "solution_missing_source"
    DUPLICATE_SOLUTION = "duplicate_solution"
    POSSIBLE_DUPLICATE_ISSUE = "possible_duplicate_issue"
    OUT_OF_SCOPE_REVIEW = "out_of_scope_review"
    LOW_CAUSAL_DEPTH = "low_causal_depth"


@dataclass(frozen=True)
class QualityMatch:
    kind: str
    left_id: str
    right_id: str
    score: float


@dataclass(frozen=True)
class IssueQualityProfile:
    name: str
    core_terms: tuple[str, ...] = ()
    out_of_scope_terms: tuple[str, ...] = ()
    hard_out_of_scope_terms: tuple[str, ...] = ()
    causal_terms: tuple[str, ...] = (
        "因为",
        "由于",
        "导致",
        "造成",
        "引发",
        "形成",
        "削弱",
        "影响",
        "制约",
        "不足",
        "缺失",
        "不清",
        "不一致",
    )


DRUG_PAYMENT_STANDARD_PROFILE = IssueQualityProfile(
    name="drug_payment_standard",
    core_terms=(
        "医保药品支付标准",
        "支付标准",
        "医保",
        "药品",
        "集采",
        "中选",
        "挂网",
        "原研",
        "仿制药",
        "通用名",
        "报销",
        "采购",
        "结余留用",
    ),
    out_of_scope_terms=(
        "商保",
        "商业保险",
        "理赔",
        "处方流转",
        "健康管理",
        "特病定点",
        "直接结算",
        "立项指南",
        "注册挂网",
    ),
    hard_out_of_scope_terms=(
        "商保",
        "商业保险",
        "处方流转",
        "健康管理",
        "特病定点",
        "直接结算",
        "立项指南",
        "市场预期",
        "续约",
        "低价报价",
        "报量",
        "参标",
        "注册挂网",
        "监管强度",
        "医院监管收入",
        "高价药被挤出",
    ),
)


@dataclass(frozen=True)
class IssueQualityReport:
    issue_id: str
    flags: tuple[IssueQualityFlag, ...] = ()
    matches: tuple[QualityMatch, ...] = ()
    action: str = "accept"
    profile_name: str | None = None
    notes: tuple[str, ...] = ()

    def as_attributes(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "quality_flags": [flag.value for flag in self.flags],
            "quality_action": self.action,
        }
        if self.profile_name:
            payload["quality_profile"] = self.profile_name
        if self.matches:
            payload["quality_matches"] = [
                {
                    "kind": match.kind,
                    "left_id": match.left_id,
                    "right_id": match.right_id,
                    "score": round(match.score, 3),
                }
                for match in self.matches
            ]
        if self.notes:
            payload["quality_notes"] = list(self.notes)
        return payload


def review_scene_issue_quality(
    issues: list[IssueDict],
    *,
    profile: IssueQualityProfile | None = None,
) -> list[IssueQualityReport]:
    reports = [review_issue_quality(issue, profile=profile) for issue in issues]
    duplicate_matches = _cross_issue_duplicate_matches(issues)
    if not duplicate_matches:
        return reports

    matches_by_issue: dict[str, list[QualityMatch]] = {}
    for match in duplicate_matches:
        matches_by_issue.setdefault(match.left_id, []).append(match)
        matches_by_issue.setdefault(match.right_id, []).append(match)

    merged: list[IssueQualityReport] = []
    for report in reports:
        issue_matches = matches_by_issue.get(report.issue_id, [])
        if not issue_matches:
            merged.append(report)
            continue
        flags = _stable_flags([*report.flags, IssueQualityFlag.POSSIBLE_DUPLICATE_ISSUE])
        merged.append(
            IssueQualityReport(
                issue_id=report.issue_id,
                flags=flags,
                matches=(*report.matches, *issue_matches),
                action=_action_for_flags(flags),
                profile_name=report.profile_name,
                notes=report.notes,
            )
        )
    return merged


def review_issue_quality(
    issue: IssueDict,
    *,
    profile: IssueQualityProfile | None = None,
) -> IssueQualityReport:
    flags: list[IssueQualityFlag] = []
    matches: list[QualityMatch] = []
    notes: list[str] = []
    solutions = [s for s in issue.get("solutions") or [] if isinstance(s, dict)]

    if not _has_source(issue):
        flags.append(IssueQualityFlag.ISSUE_MISSING_SOURCE)
    if not solutions:
        flags.append(IssueQualityFlag.MISSING_SOLUTION)

    for solution in solutions:
        if not _has_source(solution):
            flags.append(IssueQualityFlag.SOLUTION_MISSING_SOURCE)
            break

    solution_matches = _duplicate_solution_matches(solutions)
    if solution_matches:
        flags.append(IssueQualityFlag.DUPLICATE_SOLUTION)
        matches.extend(solution_matches)

    if profile is not None:
        text = _issue_text(issue)
        if _looks_out_of_scope(text, profile):
            flags.append(IssueQualityFlag.OUT_OF_SCOPE_REVIEW)
            notes.append("contains profile out-of-scope terms without enough core topic anchors")
        if _has_low_causal_depth(text, profile):
            flags.append(IssueQualityFlag.LOW_CAUSAL_DEPTH)
            notes.append("description reads as a phenomenon without an explicit cause/effect chain")

    stable = _stable_flags(flags)
    return IssueQualityReport(
        issue_id=str(issue.get("id") or ""),
        flags=stable,
        matches=tuple(matches),
        action=_action_for_flags(stable),
        profile_name=profile.name if profile else None,
        notes=tuple(notes),
    )


def profile_by_name(name: str | None) -> IssueQualityProfile | None:
    if name in {None, "", "none"}:
        return None
    if name == DRUG_PAYMENT_STANDARD_PROFILE.name:
        return DRUG_PAYMENT_STANDARD_PROFILE
    raise ValueError(f"unknown issue quality profile: {name}")


def _action_for_flags(flags: tuple[IssueQualityFlag, ...]) -> str:
    if not flags:
        return "accept"
    return "needs_review"


def _stable_flags(flags: list[IssueQualityFlag]) -> tuple[IssueQualityFlag, ...]:
    seen: set[IssueQualityFlag] = set()
    ordered: list[IssueQualityFlag] = []
    for flag in flags:
        if flag in seen:
            continue
        seen.add(flag)
        ordered.append(flag)
    return tuple(ordered)


def _has_source(row: IssueDict) -> bool:
    if row.get("source_doc_ids"):
        return True
    for citation in row.get("citations") or []:
        if not isinstance(citation, dict):
            continue
        if citation.get("doc_id") and str(citation.get("snippet") or "").strip():
            return True
    return False


def _duplicate_solution_matches(solutions: list[IssueDict]) -> list[QualityMatch]:
    matches: list[QualityMatch] = []
    for left_index, left in enumerate(solutions):
        left_text = _solution_text(left)
        for right in solutions[left_index + 1 :]:
            right_text = _solution_text(right)
            score = _text_similarity(left_text, right_text)
            if score < 0.62 and not _contains_normalized(left_text, right_text):
                continue
            matches.append(
                QualityMatch(
                    kind="duplicate_solution",
                    left_id=str(left.get("id") or ""),
                    right_id=str(right.get("id") or ""),
                    score=score,
                )
            )
    return matches


def _cross_issue_duplicate_matches(issues: list[IssueDict]) -> list[QualityMatch]:
    matches: list[QualityMatch] = []
    for left_index, left in enumerate(issues):
        left_text = _issue_text(left)
        for right in issues[left_index + 1 :]:
            right_text = _issue_text(right)
            score = _text_similarity(left_text, right_text)
            if score < 0.5:
                continue
            matches.append(
                QualityMatch(
                    kind="possible_duplicate_issue",
                    left_id=str(left.get("id") or ""),
                    right_id=str(right.get("id") or ""),
                    score=score,
                )
            )
    return matches


def _looks_out_of_scope(text: str, profile: IssueQualityProfile) -> bool:
    if any(term in text for term in profile.hard_out_of_scope_terms):
        return True
    if not any(term in text for term in profile.out_of_scope_terms):
        return False
    core_hits = sum(1 for term in profile.core_terms if term in text)
    return core_hits < 2


def _has_low_causal_depth(text: str, profile: IssueQualityProfile) -> bool:
    causal_hits = sum(1 for term in profile.causal_terms if term in text)
    return causal_hits == 0


def _issue_text(issue: IssueDict) -> str:
    parts = [
        str(issue.get("label") or ""),
        str(issue.get("description") or ""),
        str(issue.get("resolution_notes") or ""),
    ]
    return " ".join(parts)


def _solution_text(solution: IssueDict) -> str:
    return " ".join(
        [
            str(solution.get("label") or ""),
            str(solution.get("description") or ""),
        ]
    )


_NOISE_RE = re.compile(r"[\s,.;:，。；：、（）()【】\\[\\]\"'“”‘’`]+")


def _normalize(text: str) -> str:
    return _NOISE_RE.sub("", text).lower()


def _contains_normalized(left: str, right: str) -> bool:
    a = _normalize(left)
    b = _normalize(right)
    return min(len(a), len(b)) >= 10 and (a in b or b in a)


def _text_similarity(left: str, right: str) -> float:
    left_norm = _normalize(left)
    right_norm = _normalize(right)
    if not left_norm or not right_norm:
        return 0.0
    if left_norm == right_norm:
        return 1.0
    bigram_score = _overlap(_ngrams(left_norm, 2), _ngrams(right_norm, 2))
    char_score = _overlap(set(left_norm), set(right_norm))
    return max(bigram_score, char_score * 0.82)


def _ngrams(text: str, size: int) -> set[str]:
    if len(text) <= size:
        return {text}
    return {text[index : index + size] for index in range(len(text) - size + 1)}


def _overlap(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / min(len(left), len(right))
