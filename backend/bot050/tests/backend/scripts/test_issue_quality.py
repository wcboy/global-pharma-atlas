from __future__ import annotations

from bot050.scripts.issue_quality import (
    DRUG_PAYMENT_STANDARD_PROFILE,
    IssueQualityFlag,
    review_issue_quality,
    review_scene_issue_quality,
)


def issue(
    issue_id: str,
    label: str,
    *,
    description: str = "",
    source_doc_ids: list[str] | None = None,
    citations: list[dict[str, object]] | None = None,
    solutions: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "id": issue_id,
        "label": label,
        "description": description,
        "source_doc_ids": source_doc_ids or [],
        "citations": citations or [],
        "solutions": solutions or [],
    }


def solution(
    solution_id: str,
    label: str,
    *,
    description: str = "",
    source_doc_ids: list[str] | None = None,
    citations: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "id": solution_id,
        "label": label,
        "description": description,
        "source_doc_ids": source_doc_ids or [],
        "citations": citations or [],
    }


def test_review_issue_quality_flags_missing_solution_and_source() -> None:
    report = review_issue_quality(
        issue(
            "issue_missing",
            "零差率压制议价",
            description="支付标准本可激励医院议价，但零差率削弱议价降价功能。",
        )
    )

    assert report.issue_id == "issue_missing"
    assert IssueQualityFlag.MISSING_SOLUTION in report.flags
    assert IssueQualityFlag.ISSUE_MISSING_SOURCE in report.flags
    assert report.action == "needs_review"


def test_review_issue_quality_detects_duplicate_solution_rows() -> None:
    report = review_issue_quality(
        issue(
            "issue_dup_sol",
            "集采协同落地不足",
            description="支付标准与集采中选价协同不足，削弱医疗机构优先使用中选产品。",
            citations=[{"doc_id": "doc-a", "snippet": "协同不足"}],
            solutions=[
                solution(
                    "sol_a",
                    "绩效考核促中选使用",
                    description="把集采中选品种优先使用纳入科室和医师绩效考核。",
                    citations=[{"doc_id": "doc-a", "snippet": "纳入绩效考核"}],
                ),
                solution(
                    "sol_b",
                    "绩效考核压实中选优先",
                    description="把集采中选品种优先使用纳入科室和医师绩效考核，形成院内约束。",
                    citations=[{"doc_id": "doc-b", "snippet": "科室和医师绩效考核"}],
                ),
            ],
        )
    )

    assert IssueQualityFlag.DUPLICATE_SOLUTION in report.flags
    assert any(pair.left_id == "sol_a" and pair.right_id == "sol_b" for pair in report.matches)


def test_review_scene_issue_quality_detects_cross_issue_duplicates() -> None:
    reports = review_scene_issue_quality(
        [
            issue(
                "issue_a",
                "原仿价差推广难",
                description="非中选原研药价差较大，地方担心患者自付差额和舆情。",
                citations=[{"doc_id": "doc-a", "snippet": "价差较大"}],
                solutions=[
                    solution("sol_a", "分步过渡", citations=[{"doc_id": "doc-a", "snippet": "过渡"}])
                ],
            ),
            issue(
                "issue_b",
                "患者舆论阻力大",
                description="非中选原研药支付标准推进因价差和自付比例引发患者反对与舆论。",
                citations=[{"doc_id": "doc-b", "snippet": "患者反对"}],
                solutions=[
                    solution("sol_b", "334分步过渡", citations=[{"doc_id": "doc-b", "snippet": "334"}])
                ],
            ),
        ]
    )

    by_id = {report.issue_id: report for report in reports}
    assert IssueQualityFlag.POSSIBLE_DUPLICATE_ISSUE in by_id["issue_a"].flags
    assert IssueQualityFlag.POSSIBLE_DUPLICATE_ISSUE in by_id["issue_b"].flags


def test_drug_payment_standard_profile_flags_scope_and_causal_depth() -> None:
    report = review_issue_quality(
        issue(
            "issue_scope",
            "商保理赔难引纠纷",
            description="商保理赔流程复杂，医院与患者容易出现争议。",
            citations=[{"doc_id": "doc-a", "snippet": "商保理赔"}],
            solutions=[
                solution(
                    "sol_scope",
                    "优化商保理赔衔接",
                    citations=[{"doc_id": "doc-a", "snippet": "理赔衔接"}],
                )
            ],
        ),
        profile=DRUG_PAYMENT_STANDARD_PROFILE,
    )

    assert IssueQualityFlag.OUT_OF_SCOPE_REVIEW in report.flags
    assert IssueQualityFlag.LOW_CAUSAL_DEPTH in report.flags
