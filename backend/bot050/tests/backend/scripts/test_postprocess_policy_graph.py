from __future__ import annotations

from bot050.scripts.issue_quality import DRUG_PAYMENT_STANDARD_PROFILE
from bot050.scripts.postprocess_policy_graph import build_postprocess_plan, is_policy_tool_like


def entity(
    entity_id: str,
    label: str,
    *,
    node_kind: str = "actor",
    actor_type: str = "government",
    attributes: dict[str, object] | None = None,
    sub_entity_ids: list[str] | None = None,
    citations: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "id": entity_id,
        "label": label,
        "node_kind": node_kind,
        "actor_type": actor_type,
        "attributes": attributes or {},
        "sub_entity_ids": sub_entity_ids or [],
        "citations": citations or [],
    }


def relation(
    relation_id: str,
    src_id: str,
    dst_id: str,
    *,
    label: str = "",
    description: str | None = None,
    attributes: dict[str, object] | None = None,
) -> dict[str, object]:
    return {
        "id": relation_id,
        "src_id": src_id,
        "dst_id": dst_id,
        "label": label,
        "description": description,
        "attributes": attributes or {},
    }


def issue(
    issue_id: str,
    *,
    anchored_relation_ids: list[str],
    anchored_entity_ids: list[str] | None = None,
    label: str = "",
    description: str | None = None,
    source_doc_ids: list[str] | None = None,
    citations: list[dict[str, object]] | None = None,
    solutions: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "id": issue_id,
        "label": label or issue_id,
        "description": description,
        "attributes": {},
        "anchored_relation_ids": anchored_relation_ids,
        "anchored_entity_ids": anchored_entity_ids or [],
        "source_doc_ids": source_doc_ids or [],
        "citations": citations or [],
        "solutions": solutions or [],
    }


def test_is_policy_tool_like_handles_policy_documents_without_hiding_research_centers() -> None:
    assert is_policy_tool_like(entity("tool", "口腔种植专项治理通知(医保发〔2022〕27号)"))
    assert is_policy_tool_like(entity("zero_rate", "口腔种植技耗分离零差率政策", actor_type="other"))
    assert not is_policy_tool_like(entity("center", "北京大学公共政策研究中心", actor_type="association"))
    assert not is_policy_tool_like(entity("institute", "北京博锐开放政策研究院", actor_type="association"))
    assert not is_policy_tool_like(entity("workgroup", "浙江省医疗政策工作组", actor_type="government"))


def test_build_postprocess_plan_keeps_category_parent_out_of_entity_mutations() -> None:
    scene_id = "sc_1"
    entities = [
        entity("gov_a", "国家医保局"),
        entity("gov_b", "四川省医保局"),
        entity("provider", "口腔医疗机构", actor_type="provider"),
        entity("tool", "口腔种植体系统集中带量采购", node_kind="instrument", actor_type="other"),
    ]
    relations = [
        relation("rel_tool", "gov_a", "tool"),
        relation("rel_actor", "gov_b", "provider"),
    ]
    issues = [
        issue("issue_tool", anchored_relation_ids=["rel_tool"]),
        issue("issue_none", anchored_relation_ids=["rel_actor"]),
    ]

    plan = build_postprocess_plan(
        scene_id=scene_id,
        scene_entities=entities,
        global_entities=entities,
        relations=relations,
        issues=issues,
    )

    assert plan.entity_creates == []
    assert plan.entity_updates == [
        {
            "id": "tool",
            "attributes": {"policy_tool": True},
        }
    ]
    assert plan.relation_updates == [
        {
            "id": "rel_tool",
            "attributes": {"policy_tools": ["口腔种植体系统集中带量采购"]},
        }
    ]
    assert plan.issue_updates == [
        {
            "id": "issue_tool",
            "attributes": {
                "policy_tools": ["口腔种植体系统集中带量采购"],
                "policy_tool_match_source": "anchored_relation",
            },
        },
        {
            "id": "issue_none",
            "attributes": {
                "policy_tools": ["无"],
                "policy_tool_match_source": "unmatched",
            },
        },
    ]


def test_build_postprocess_plan_classifies_issues_from_relation_attributes_and_issue_text() -> None:
    scene_id = "sc_1"
    entities = [
        entity("insurer", "商业保险公司", actor_type="payer"),
        entity("hospital", "医疗机构", actor_type="provider"),
        entity("tool_catalog", "创新药目录", node_kind="instrument", actor_type="other"),
        entity("tool_audit", "医保基金飞行检查机制", node_kind="instrument", actor_type="other"),
    ]
    relations = [
        relation(
            "rel_actor_attr",
            "insurer",
            "hospital",
            attributes={"policy_tools": ["医保基金飞行检查机制"]},
        ),
        relation("rel_actor_text", "insurer", "hospital"),
    ]
    issues = [
        issue("issue_attr", anchored_relation_ids=["rel_actor_attr"], label="医院申诉机制不足"),
        issue(
            "issue_text",
            anchored_relation_ids=["rel_actor_text"],
            label="创新药目录院内衔接慢",
            description="创新药目录落地后，院内准入和支付衔接仍然滞后。",
        ),
    ]

    plan = build_postprocess_plan(
        scene_id=scene_id,
        scene_entities=entities,
        global_entities=entities,
        relations=relations,
        issues=issues,
    )

    issue_updates = {row["id"]: row["attributes"] for row in plan.issue_updates}
    assert issue_updates["issue_attr"] == {
        "policy_tools": ["医保基金飞行检查机制"],
        "policy_tool_match_source": "anchored_relation_attribute",
    }
    assert issue_updates["issue_text"] == {
        "policy_tools": ["创新药目录"],
        "policy_tool_match_source": "issue_text",
    }


def test_build_postprocess_plan_can_annotate_issue_quality_profile() -> None:
    scene_id = "sc_quality"
    issues = [
        issue(
            "issue_missing_solution",
            anchored_relation_ids=[],
            label="零差率压制议价",
            description="支付标准本可激励医院议价，但零差率要求医院低价买进也只能低价卖出，导致议价功能削弱。",
        )
    ]

    plan = build_postprocess_plan(
        scene_id=scene_id,
        scene_entities=[],
        global_entities=[],
        relations=[],
        issues=issues,
        quality_profile=DRUG_PAYMENT_STANDARD_PROFILE,
    )

    assert plan.issue_updates == [
        {
            "id": "issue_missing_solution",
            "attributes": {
                "policy_tools": ["无"],
                "policy_tool_match_source": "unmatched",
                "quality_flags": ["issue_missing_source", "missing_solution"],
                "quality_action": "needs_review",
                "quality_profile": "drug_payment_standard",
            },
        }
    ]


def test_build_postprocess_plan_merges_relation_attributes_and_issue_text_tools() -> None:
    scene_id = "sc_1"
    entities = [
        entity("company", "配送企业", actor_type="supplier"),
        entity("provider", "口腔医疗机构", actor_type="provider"),
        entity("tool_procurement", "口腔种植体系统集中带量采购", node_kind="instrument", actor_type="other"),
        entity("tool_delivery", "集采配送考核机制", node_kind="instrument", actor_type="other"),
        entity("tool_warranty", "种植体保修期限管理", node_kind="instrument", actor_type="other"),
    ]
    relations = [
        relation(
            "rel_delivery_attr",
            "company",
            "provider",
            attributes={"policy_tools": ["集采配送考核机制"]},
        )
    ]
    issues = [
        issue(
            "issue_mixed",
            anchored_relation_ids=["rel_delivery_attr"],
            label="保修期限缩水无统一标准",
            description="集采后部分厂商压缩保修期限。",
        )
    ]

    plan = build_postprocess_plan(
        scene_id=scene_id,
        scene_entities=entities,
        global_entities=entities,
        relations=relations,
        issues=issues,
    )

    assert plan.issue_updates == [
        {
            "id": "issue_mixed",
            "attributes": {
                "policy_tools": [
                    "集采配送考核机制",
                    "口腔种植体系统集中带量采购",
                    "种植体保修期限管理",
                ],
                "policy_tool_match_source": "issue_text",
            },
        }
    ]


def test_build_postprocess_plan_classifies_oral_implant_issues_from_short_terms() -> None:
    scene_id = "sc_oral"
    entities = [
        entity("delivery_company", "配送企业", actor_type="supplier"),
        entity("provider", "口腔医疗机构", actor_type="provider"),
        entity("tool_procurement", "口腔种植体系统集中带量采购", node_kind="instrument", actor_type="other"),
        entity("tool_delivery", "集采配送考核机制", node_kind="instrument", actor_type="other"),
        entity("tool_warranty", "种植体保修期限管理", node_kind="instrument", actor_type="other"),
        entity("tool_separation", "种植牙耗技分离定价模式", node_kind="instrument", actor_type="other"),
        entity("tool_zero_rate", "口腔种植技耗分离零差率政策", actor_type="other"),
    ]
    relations = [
        relation(
            "rel_delivery",
            "delivery_company",
            "provider",
            label="配送中选产品",
            description="配送企业向医疗机构配送集采中选产品。",
        )
    ]
    issues = [
        issue(
            "issue_delivery",
            anchored_relation_ids=["rel_delivery"],
            label="配送覆盖不足，小机构配送难",
            description="配送企业终端市场覆盖范围不足，影响集采产品在基层医疗机构可及性。",
        ),
        issue(
            "issue_warranty",
            anchored_relation_ids=[],
            label="保修期限缩水无统一标准",
            description="集采后部分厂商压缩保修期限，医疗机构无法稳定约束供应商。",
        ),
        issue(
            "issue_separation",
            anchored_relation_ids=[],
            label="技耗分离比例僵化",
            description="技耗分离严格框定40%材料费和60%服务费比例，复杂病例难以调整。",
        ),
        issue(
            "issue_zero_rate",
            anchored_relation_ids=[],
            label="零差率政策影响公立医院回款",
            description="零差率收费政策压缩耗材加成后，公立医院垫资和回款压力上升。",
        ),
    ]

    plan = build_postprocess_plan(
        scene_id=scene_id,
        scene_entities=entities,
        global_entities=entities,
        relations=relations,
        issues=issues,
    )

    issue_updates = {row["id"]: row["attributes"] for row in plan.issue_updates}
    assert issue_updates["issue_delivery"]["policy_tools"] == [
        "口腔种植体系统集中带量采购",
        "集采配送考核机制",
    ]
    assert issue_updates["issue_warranty"]["policy_tools"] == [
        "口腔种植体系统集中带量采购",
        "种植体保修期限管理",
    ]
    assert issue_updates["issue_separation"]["policy_tools"] == [
        "种植牙耗技分离定价模式",
        "口腔种植技耗分离零差率政策",
    ]
    assert issue_updates["issue_zero_rate"]["policy_tools"] == [
        "种植牙耗技分离定价模式",
        "口腔种植技耗分离零差率政策",
    ]


def test_build_postprocess_plan_does_not_update_existing_category_parent_metadata() -> None:
    existing_parent = entity(
        "parent",
        "政府监管",
        attributes={
            "postprocess_role": "category_parent",
            "postprocess_scene_ids": ["sc_existing"],
            "postprocess_child_ids_by_scene": {"sc_existing": ["old_child"]},
        },
        sub_entity_ids=["old_child"],
    )
    entities = [
        entity("gov_a", "国家医保局"),
        entity("gov_b", "四川省医保局"),
    ]

    plan = build_postprocess_plan(
        scene_id="sc_new",
        scene_entities=entities,
        global_entities=[*entities, existing_parent],
        relations=[],
        issues=[],
    )

    assert plan.entity_creates == []
    assert plan.entity_updates == []


def test_build_postprocess_plan_uses_cited_globals_for_policy_tool_matching() -> None:
    scene_id = "sc_1"
    scene_entities = [
        entity("gov_a", "国家医保局"),
        entity("gov_b", "四川省医保局"),
    ]
    cited_only = entity(
        "tool_cited",
        "医保基金飞行检查机制",
        node_kind="instrument",
        actor_type="other",
        citations=[{"doc_id": "doc_scene", "snippet": "医保基金飞行检查机制"}],
    )
    other_scene = entity(
        "tool_other",
        "创新药目录",
        node_kind="instrument",
        actor_type="other",
        citations=[{"doc_id": "doc_other", "snippet": "创新药目录"}],
    )
    issues = [
        issue(
            "issue_cited_tool",
            anchored_relation_ids=[],
            label="医保基金飞行检查机制落地执行不足",
        )
    ]

    plan = build_postprocess_plan(
        scene_id=scene_id,
        scene_entities=scene_entities,
        global_entities=[*scene_entities, cited_only, other_scene],
        relations=[],
        issues=issues,
        scene_reference_ids={"doc_scene"},
    )

    assert plan.entity_creates == []
    assert plan.issue_updates == [
        {
            "id": "issue_cited_tool",
            "attributes": {
                "policy_tools": ["医保基金飞行检查机制"],
                "policy_tool_match_source": "issue_text",
            },
        }
    ]


def test_build_postprocess_plan_does_not_create_general_parents_for_node_types() -> None:
    scene_id = "sc_1"
    entities = [
        entity("payer_a", "医保统筹账户", actor_type="payer"),
        entity("payer_b", "商业保险公司", actor_type="payer"),
        entity("patient_a", "慢病患者", actor_type="patient"),
        entity("patient_b", "罕见病患者", actor_type="patient"),
        entity("tpa_a", "TPA服务商甲", actor_type="intermediary"),
        entity("tpa_b", "经纪服务机构乙", actor_type="intermediary"),
        entity("assoc_a", "保险行业协会", actor_type="association"),
        entity("assoc_b", "药学会", actor_type="association"),
        entity("media_a", "新闻媒体A", actor_type="media"),
        entity("media_b", "财经媒体B", actor_type="media"),
        entity("other_a", "专家评审组", actor_type="other"),
        entity("other_b", "第三方评审委员会", actor_type="other"),
        entity("platform_a", "处方流转平台", node_kind="platform", actor_type="other"),
        entity("platform_b", "统一支付结算平台", node_kind="platform", actor_type="other"),
    ]

    plan = build_postprocess_plan(
        scene_id=scene_id,
        scene_entities=entities,
        global_entities=entities,
        relations=[],
        issues=[],
    )

    assert plan.entity_creates == []
    assert plan.entity_updates == []
