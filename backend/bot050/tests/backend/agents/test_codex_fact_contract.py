"""Structured contract for local Codex fact extraction."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from bot050.agents.codex_fact_contract import CodexFactExtractionResult


def _result_with_fact(**overrides):
    fact = {
        "client_ref": "fact_1",
        "fact_type": "metric_observation",
        "subject_label": "浙丽保",
        "predicate": "赔付率",
        "object_text": "三年累计赔付率 95.4%",
        "metric_key": "claim_ratio",
        "value": 95.4,
        "value_text": "95.4%",
        "unit": "%",
        "time_period": "三年累计",
        "geography": "丽水",
        "source_doc_ids": ["att_1"],
        "linked_entity_ids": ["ent_1"],
        "linked_relation_ids": [],
        "linked_issue_ids": [],
        "linked_solution_ids": [],
        "material_type": "interview",
        "description": "丽水访谈材料记录浙丽保三年赔付效率。",
        "confidence": "direct",
        "attributes": {},
        "tags": ["惠民保"],
        "extra": {},
        "citations": [
            {
                "doc_id": "att_1",
                "snippet": "三年累计惠及221万人次，赔付6.2亿元，赔付率95.4%。",
            }
        ],
    }
    fact.update(overrides)
    return {
        "summary": "抽取 1 条事实。",
        "read_receipts": {
            "entity_ids": ["ent_1"],
            "relation_ids": [],
            "group_ids": [],
            "issue_ids": [],
            "solution_ids": [],
        },
        "facts": [fact],
        "warnings": [],
    }


def test_accepts_traceable_linked_metric_fact() -> None:
    result = CodexFactExtractionResult.model_validate(_result_with_fact())

    assert len(result.operations) == 1
    fact = result.operations[0].input
    assert fact.metric_key == "claim_ratio"
    assert fact.value == 95.4
    assert fact.linked_entity_ids == ["ent_1"]


def test_accepts_add_fact_operations_shape() -> None:
    legacy = _result_with_fact()
    fact = legacy["facts"][0]
    result = CodexFactExtractionResult.model_validate(
        {
            "summary": "抽取 1 条事实。",
            "read_receipts": legacy["read_receipts"],
            "operations": [{"tool": "add_fact", "input": fact, "client_ref": "fact_1"}],
            "facts": [],
            "warnings": [],
        }
    )

    assert result.operations[0].tool == "add_fact"
    assert result.operations[0].input.subject_label == "浙丽保"


def test_rejects_fact_without_citations() -> None:
    with pytest.raises(ValidationError):
        CodexFactExtractionResult.model_validate(_result_with_fact(citations=[]))


def test_rejects_unlinked_fact_without_explicit_reason() -> None:
    with pytest.raises(ValidationError):
        CodexFactExtractionResult.model_validate(
            _result_with_fact(
                linked_entity_ids=[],
                linked_relation_ids=[],
                linked_issue_ids=[],
                linked_solution_ids=[],
            )
        )


def test_allows_unlinked_fact_with_reason() -> None:
    result = CodexFactExtractionResult.model_validate(
        _result_with_fact(
            linked_entity_ids=[],
            linked_relation_ids=[],
            linked_issue_ids=[],
            linked_solution_ids=[],
            attributes={"unlinked_reason": "scene snapshot lacks this policy product"},
        )
    )

    assert result.operations[0].input.attributes["unlinked_reason"]
