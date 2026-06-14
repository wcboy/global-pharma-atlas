"""Pure-function pairwise fuzzy scoring.

Mirrors `EntityAligner._stage_2_fuzzy`'s ratio + threshold so retroactive
duplicate detection (services/entity_merge.py) uses the exact same
notion of "close enough" as ingest-time alignment. Centralizing here
means future tuning of the threshold (e.g. 92 → 90) updates both paths
in one edit.

Pure: no DB, no `Entity` import, no actor_type bucketing — that's the
caller's responsibility (entity_merge groups by actor_type before
calling these helpers).
"""

from __future__ import annotations

from rapidfuzz import fuzz

DEFAULT_FUZZY_THRESHOLD = 92


def pairwise_fuzzy_score(label_a: str, label_b: str) -> float:
    return fuzz.token_sort_ratio(label_a, label_b)


def is_fuzzy_match(
    label_a: str,
    label_b: str,
    *,
    threshold: int = DEFAULT_FUZZY_THRESHOLD,
) -> bool:
    return pairwise_fuzzy_score(label_a, label_b) >= threshold
