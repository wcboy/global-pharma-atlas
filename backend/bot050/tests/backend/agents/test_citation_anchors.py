from __future__ import annotations

import pytest
from pydantic import ValidationError

from bot050.agents.citation_anchors import (
    CitationAnchorError,
    build_source_anchors,
    validate_codex_fact_result_citations,
    validate_codex_result_citations,
)
from bot050.agents.codex_contract import CodexExtractionResult, CodexOperation
from bot050.agents.codex_fact_contract import CodexFactExtractionResult
from bot050.api.routes.agent import (
    _build_codex_extraction_prompt,
    _build_codex_fact_extraction_prompt,
)
from bot050.persistence.models import AgentSession


def _attachment_text() -> str:
    return "\n".join(
        [
            "Source relative path: 政策原文下载/宁夏医保目录通知.html",
            "Source sha256: abc123",
            "Chunk: 1/1",
            "",
            "Extracted text:",
            "--- page 1 ---",
            "近期，自治区医疗保障局联合自治区人力资源和社会保障厅印发了《2024年医保药品目录》。",
            "同时对执行“双通道”政策的药品品种进行了调整，优化了“双通道”支付机制。",
        ]
    )


def test_codex_relation_operations_require_citations() -> None:
    with pytest.raises(ValidationError):
        CodexOperation.model_validate(
            {
                "tool": "add_relation",
                "input": {
                    "src": "医保部门",
                    "dst": "双通道支付机制",
                    "label": "优化支付机制",
                    "interaction_type": "policy_flow",
                    "description_short": "医保部门优化双通道支付机制。",
                },
            }
        )


def test_validate_codex_result_citations_anchors_snippet_to_attachment_text() -> None:
    anchors = build_source_anchors(
        [
            {
                "id": "att_1",
                "filename": "001_01__宁夏医保目录通知.html.txt",
                "text": _attachment_text(),
            }
        ],
        max_lines_per_anchor=2,
    )
    result = CodexExtractionResult.model_validate(
        {
            "summary": "抽取 1 条关系。",
            "read_receipts": {
                "entity_ids": [],
                "relation_ids": [],
                "group_ids": [],
                "issue_ids": [],
                "solution_ids": [],
            },
            "operations": [
                {
                    "tool": "add_relation",
                    "input": {
                        "src": "宁夏2024年医保药品目录",
                        "dst": "双通道支付机制",
                        "label": "优化支付机制",
                        "interaction_type": "policy_flow",
                        "description_short": "目录执行调整优化双通道支付机制。",
                        "citations": [
                            {
                                "doc_id": "att_1",
                                "snippet": "优化了“双通道”支付机制。",
                            }
                        ],
                    },
                }
            ],
            "warnings": [],
        }
    )

    anchored = validate_codex_result_citations(result, anchors)

    citation = anchored.operations[0].input.citations[0]
    assert citation.anchor_id == "att_1#p001-l007-l008"
    assert citation.source_path == "政策原文下载/宁夏医保目录通知.html"
    assert citation.page == 1
    assert citation.line_start == 7
    assert citation.line_end == 8
    assert citation.offset_start is not None
    assert citation.offset_end is not None
    assert citation.evidence_role == "relation_evidence"
    assert citation.quote_hash is not None


def test_validate_codex_result_citations_rejects_unmatched_snippet() -> None:
    anchors = build_source_anchors(
        [{"id": "att_1", "filename": "source.txt", "text": _attachment_text()}],
        max_lines_per_anchor=2,
    )
    result = CodexExtractionResult.model_validate(
        {
            "summary": "抽取 1 条关系。",
            "read_receipts": {
                "entity_ids": [],
                "relation_ids": [],
                "group_ids": [],
                "issue_ids": [],
                "solution_ids": [],
            },
            "operations": [
                {
                    "tool": "add_relation",
                    "input": {
                        "src": "医保部门",
                        "dst": "支付机制",
                        "label": "支持价格保密",
                        "interaction_type": "policy_flow",
                        "citations": [
                            {
                                "doc_id": "att_1",
                                "snippet": "原文里没有这一句。",
                            }
                        ],
                    },
                }
            ],
            "warnings": [],
        }
    )

    with pytest.raises(CitationAnchorError):
        validate_codex_result_citations(result, anchors)


def test_codex_extraction_prompt_includes_source_anchor_index() -> None:
    attachments = [
        {
            "id": "att_1",
            "filename": "001_01__宁夏医保目录通知.html.txt",
            "mime_type": "text/plain",
            "kind": "text",
            "truncated": False,
            "text": _attachment_text(),
        }
    ]
    anchors = build_source_anchors(attachments, max_lines_per_anchor=2)
    prompt = _build_codex_extraction_prompt(
        system_prompt="系统提示",
        session=AgentSession.model_validate(
            {
                "id": "session_1",
                "scene_id": "scene_1",
                "title": "测试",
                "settings": {},
                "created_at": "2026-05-24T00:00:00Z",
                "updated_at": "2026-05-24T00:00:00Z",
            }
        ),
        attachments=attachments,
        source_anchors=anchors,
        scene_snapshot={"scene_id": "scene_1"},
        instructions=None,
        output_schema=__file__,
    )

    assert "# Source Anchor Index" in prompt
    assert "att_1#p001-l007-l008" in prompt
    assert "citation.anchor_id" in prompt
    assert "# Policy Research Extraction Granularity" in prompt


def test_validate_codex_fact_result_citations_anchors_snippet_to_attachment_text() -> None:
    anchors = build_source_anchors(
        [
            {
                "id": "att_1",
                "filename": "001_01__宁夏医保目录通知.html.txt",
                "text": _attachment_text(),
            }
        ],
        max_lines_per_anchor=2,
    )
    result = CodexFactExtractionResult.model_validate(
        {
            "summary": "抽取 1 条事实。",
            "read_receipts": {
                "entity_ids": ["ent_1"],
                "relation_ids": [],
                "group_ids": [],
                "issue_ids": [],
                "solution_ids": [],
            },
            "operations": [
                {
                    "tool": "add_fact",
                    "client_ref": "fact_1",
                    "input": {
                        "fact_type": "mechanism_evidence",
                        "subject_label": "宁夏2024年医保药品目录",
                        "predicate": "双通道机制调整",
                        "object_text": "对执行“双通道”政策的药品品种进行调整并优化支付机制。",
                        "source_doc_ids": ["att_1"],
                        "linked_entity_ids": ["ent_1"],
                        "linked_relation_ids": [],
                        "linked_issue_ids": [],
                        "linked_solution_ids": [],
                        "material_type": "policy",
                        "confidence": "direct",
                        "attributes": {},
                        "tags": ["双通道"],
                        "extra": {},
                        "citations": [
                            {
                                "doc_id": "att_1",
                                "snippet": "执行“双通道”政策的药品品种进行了调整",
                            }
                        ],
                    },
                }
            ],
            "facts": [],
            "warnings": [],
        }
    )

    anchored = validate_codex_fact_result_citations(result, anchors)

    citation = anchored.operations[0].input.citations[0]
    assert citation.anchor_id == "att_1#p001-l007-l008"
    assert citation.source_path == "政策原文下载/宁夏医保目录通知.html"
    assert citation.evidence_role == "fact_evidence"
    assert citation.quote_hash is not None


def test_codex_fact_extraction_prompt_includes_source_anchor_index_and_granularity() -> None:
    attachments = [
        {
            "id": "att_1",
            "filename": "001_01__宁夏医保目录通知.html.txt",
            "mime_type": "text/plain",
            "kind": "text",
            "truncated": False,
            "text": _attachment_text(),
        }
    ]
    anchors = build_source_anchors(attachments, max_lines_per_anchor=2)
    prompt = _build_codex_fact_extraction_prompt(
        system_prompt="系统提示",
        session=AgentSession.model_validate(
            {
                "id": "session_1",
                "scene_id": "scene_1",
                "title": "测试",
                "settings": {},
                "created_at": "2026-05-24T00:00:00Z",
                "updated_at": "2026-05-24T00:00:00Z",
            }
        ),
        attachments=attachments,
        source_anchors=anchors,
        scene_snapshot={"scene_id": "scene_1"},
        instructions=None,
        output_schema=__file__,
    )

    assert "# Source Anchor Index" in prompt
    assert "att_1#p001-l007-l008" in prompt
    assert "# Policy Research Extraction Granularity" in prompt
    assert "fact_evidence" in prompt
