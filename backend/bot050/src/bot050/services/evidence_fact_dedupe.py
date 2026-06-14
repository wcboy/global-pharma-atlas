"""Deduplication helpers for Evidence / Fact rows."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from typing import Any, Protocol, TypeVar


class FactLike(Protocol):
    scene_id: str
    fact_type: str
    subject_label: str
    predicate: str | None
    object_text: str


_PUNCT_RE = re.compile(r"[，,。；;：:、！!？?（）()\[\]【】{}《》<>“”\"'‘’`]")
_SPACE_RE = re.compile(r"\s+")
T = TypeVar("T", bound=FactLike)


def normalize_fact_text(value: str | None) -> str:
    """Normalize labels and fact text for deterministic exact-ish matching."""
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value).casefold()
    text = _SPACE_RE.sub("", text)
    return _PUNCT_RE.sub("", text)


def fact_fingerprint_from_fields(
    *,
    scene_id: str,
    fact_type: str,
    subject_label: str,
    predicate: str | None,
    object_text: str,
) -> str:
    parts = [
        scene_id,
        fact_type,
        normalize_fact_text(subject_label),
        normalize_fact_text(predicate),
        normalize_fact_text(object_text),
    ]
    return "\x1f".join(parts)


def fact_fingerprint(fact: FactLike | dict[str, Any]) -> str:
    if isinstance(fact, dict):
        return fact_fingerprint_from_fields(
            scene_id=str(fact.get("scene_id") or ""),
            fact_type=str(fact.get("fact_type") or ""),
            subject_label=str(fact.get("subject_label") or ""),
            predicate=fact.get("predicate"),
            object_text=str(fact.get("object_text") or ""),
        )
    return fact_fingerprint_from_fields(
        scene_id=fact.scene_id,
        fact_type=fact.fact_type,
        subject_label=fact.subject_label,
        predicate=fact.predicate,
        object_text=fact.object_text,
    )


def duplicate_fact_groups(facts: Iterable[T]) -> list[list[T]]:
    grouped: dict[str, list[T]] = defaultdict(list)
    for fact in facts:
        grouped[fact_fingerprint(fact)].append(fact)
    return [items for items in grouped.values() if len(items) > 1]


_NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?\s*(?:%|％|元|万元|亿元|人|万人|亿人|种|个|家|条)?")
_DEADLINE_TERMS = ("截止", "期限", "执行时间", "申报期", "公示期", "前完成", "前提交")


def metric_review_reason(fact: Any) -> str | None:
    """Return a lightweight review reason for metrics that should not be auto-split."""
    if getattr(fact, "fact_type", None) != "metric_observation":
        return None
    value = getattr(fact, "value", None)
    value_text = getattr(fact, "value_text", None) or ""
    object_text = getattr(fact, "object_text", None) or ""
    predicate = getattr(fact, "predicate", None) or ""
    text = f"{predicate} {value_text} {object_text}"
    numbers = _NUMBER_RE.findall(text)
    if value is None and len(numbers) >= 2:
        return "metric_observation contains multiple numeric values but value is empty"
    if value is not None and len(numbers) >= 3:
        return "metric_observation contains multiple numeric values and may need splitting"
    if value is None and any(term in text for term in _DEADLINE_TERMS):
        return "metric_observation appears to describe a deadline or process date"
    return None
