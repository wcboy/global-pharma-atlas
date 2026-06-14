"""Prompt sections shared by local Codex policy extraction jobs."""

from __future__ import annotations

from typing import Any

from bot050.agents.citation_anchors import SourceAnchor

POLICY_RESEARCH_EXTRACTION_GRANULARITY = """\
# Policy Research Extraction Granularity
- 研究边界: 只抽取直接服务当前政策研究场景的内容。会议流程、人员名单、模板、泛泛背景、相邻议题默认跳过；只有当它们解释了当前场景的政策机制、执行问题或证据口径时才保留。
- 主体节点: 只有具有行动能力的监管方、支付方、服务供给方、生产/供应企业、保险方、患者/参保人、协会、慈善组织、媒体、中介平台等才用 `add_entity`。先对齐 scene snapshot 的已有颗粒度；默认使用 `医保部门`、`商保公司`、`医疗机构`、`创新药企业`、`患者` 这类角色级节点。具体机构/公司名通常放入 aliases，除非当前场景已经是机构粒度或用户明确要求按机构/公司建模。
- 制品节点: 政策工具、保险产品、目录、清单、支付标准、集采规则、监管机制、支付机制、治理项目等无能动性对象用 `add_artifact(node_kind="instrument")`；数字系统、结算平台、追溯系统、门户、基础设施用 `add_artifact(node_kind="platform")`。不要把这些对象建成 actor。
- 关系: 只有当原文明确或强烈指向两个已入场对象之间的互动时才建边。关系标签保持机制级、短语化，例如 `制定支付标准`、`纳入目录管理`、`执行采购约束`、`提交结算信息`、`影响供应保障`。不要把同一句话拆成多条近义边。
- 问题: issue 只承接政策落地摩擦、规则缺口、激励冲突、证据口径问题、执行瓶颈、主体协同失败等。issue 必须写清“什么机制/主体行为/规则缺口导致什么问题”，不能只是主题标签。文档驱动 issue 必须有 anchored_*、source_doc_ids、attributes.policy_tools 和 citations。
- 解决方案: 只有当原文给出政策回应、治理措施、试点经验、优化方向或纠偏机制时才建 first-class solution。solution 必须挂到它实际缓解的 issue，不要只写在 issue 描述或自然语言总结里。
- 事实: `add_fact` 只承接不应膨胀成拓扑的证据细节，包括比例、数量、金额、时间窗口、分母/范围、准入阈值、执行步骤、治理安排、典型案例和限制说明。保留原始分母、时间、地域、单位和措辞。
- 证据边界: graph citation 和 fact citation 都必须从 Source Anchor Index 复制原文 snippet。无法精确锚定的句子直接跳过，不要改写成证据。
"""


def source_anchor_payload(source_anchors: list[SourceAnchor]) -> list[dict[str, Any]]:
    return [
        {
            "anchor_id": anchor.anchor_id,
            "doc_id": anchor.doc_id,
            "filename": anchor.filename,
            "source_title": anchor.source_title,
            "source_path": anchor.source_path,
            "page": anchor.page,
            "line_start": anchor.line_start,
            "line_end": anchor.line_end,
            "char_start": anchor.char_start,
            "char_end": anchor.char_end,
            "text": anchor.text,
        }
        for anchor in source_anchors
    ]
