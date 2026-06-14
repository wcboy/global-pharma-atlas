"""Evidence/Fact deduplication helpers."""

from __future__ import annotations

from dataclasses import dataclass

from bot050.services.evidence_fact_dedupe import (
    duplicate_fact_groups,
    fact_fingerprint,
    metric_review_reason,
    normalize_fact_text,
)


@dataclass
class _Fact:
    scene_id: str
    fact_type: str
    subject_label: str
    predicate: str | None
    object_text: str
    value: float | None = None
    value_text: str | None = None


def test_fingerprint_normalizes_spacing_and_punctuation() -> None:
    a = _Fact("scene", "metric_observation", "浙丽保", "赔付率", "赔付率达到 95.4%。")
    b = _Fact("scene", "metric_observation", " 浙丽保 ", "赔付率", "赔付率达到95.4%")

    assert normalize_fact_text(" 赔付率，达到 95.4%。") == "赔付率达到95.4%"
    assert fact_fingerprint(a) == fact_fingerprint(b)


def test_duplicate_groups_are_scene_scoped() -> None:
    facts = [
        _Fact("scene_a", "source_note", "目录", None, "正式执行。"),
        _Fact("scene_a", "source_note", "目录", None, "正式执行"),
        _Fact("scene_b", "source_note", "目录", None, "正式执行。"),
    ]

    groups = duplicate_fact_groups(facts)

    assert len(groups) == 1
    assert {item.scene_id for item in groups[0]} == {"scene_a"}


def test_metric_review_flags_multi_value_metrics() -> None:
    fact = _Fact(
        "scene",
        "metric_observation",
        "医保基金",
        "节约资金",
        "节约9000多万元，降幅45.45%，全年节约14个多亿。",
        value=90000000,
        value_text="9000多万元、45.45%、14个多亿",
    )

    assert metric_review_reason(fact) is not None
