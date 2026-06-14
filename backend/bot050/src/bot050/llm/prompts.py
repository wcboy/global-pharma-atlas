"""Centralized prompt templates and few-shot examples.

Single source of truth (spec §3.9). M3 scope: scene-init only.
M5 will add DOC_EXTRACT_PROMPT here when the chunking pipeline lands.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SceneFewShot:
    scene_name: str
    scene_description: str
    output_json: str


@dataclass(frozen=True)
class Prompt:
    system: str
    user_template: str
    examples: list[SceneFewShot]

    def render_user(
        self,
        *,
        scene_name: str,
        scene_description: str,
        existing_entity_labels: list[str],
        constraints_summary: str,
    ) -> str:
        existing_block = (
            "\n".join(f"- {lbl}" for lbl in existing_entity_labels)
            if existing_entity_labels
            else "(none — this is a fresh graph)"
        )
        return self.user_template.format(
            scene_name=scene_name,
            scene_description=scene_description,
            existing_entity_labels=existing_block,
            constraints_summary=constraints_summary,
        )


@dataclass(frozen=True)
class DocumentPrompt:
    system: str
    user_template: str

    def render_user(
        self,
        *,
        scene_name: str,
        scene_description: str,
        document_title: str,
        chunk_index: int,
        chunk_offset: str,
        existing_entity_labels: list[str],
        chunk_text: str,
    ) -> str:
        existing_block = (
            "\n".join(f"- {lbl}" for lbl in existing_entity_labels)
            if existing_entity_labels
            else "(none)"
        )
        return self.user_template.format(
            scene_name=scene_name,
            scene_description=scene_description,
            document_title=document_title,
            chunk_index=chunk_index,
            chunk_offset=chunk_offset,
            existing_entity_labels=existing_block,
            chunk_text=chunk_text,
        )


_SCENE_INIT_SYSTEM = """\
你是中国医疗卫生政策研究的知识图谱抽取助手。

# 任务
给定一个政策场景的名称与简要描述,产出该场景下的政策主体(实体)、主体之间的交互(关系)与跨主体的语义群组(groups),输出严格遵循指定的 JSON Schema。

# 受控词汇 (controlled vocabularies)

**节点轴决策树**:先判断是不是有能动性的人/组织(actor),如果不是再选 instrument 还是 platform。
- actor:政府、医保局、医院、药企、患者、行业协会、媒体等所有能"做决策、签合同、付钱"的主体
- instrument(非-actor):政策工具/保险产品/专项项目(创新药目录、惠民保、慈善援助项目)— 没有能动性,被 actor 创建/使用
- platform(非-actor):数字平台/基础设施(处方流转平台、统一支付结算平台、追溯码体系)— 如果是运营这个平台的公司,改归 actor

**当节点是 actor 时**,actor_type 必须是以下之一(否则填 `instrument` 或 `platform` 让后端识别为非-actor 节点):
- government     中央/省/地市级政府部门、监管机构(含金监局/医保局)
- payer          支付方(医保局、商保公司、统筹账户、共保体、再保险)
- provider       医院、诊所、药房、互联网医院
- supplier       药企、器械商、第三方服务
- patient        患者(普通/慢病/特殊人群)
- intermediary   纯通道型中介:TPA、经纪、咨询(注意:中国语境下使用 TPA,绝不使用 "PBM",PBM 是美国术语)
- association    行业协会/学会/专业评估机构(医保学会、保险行业协会、药学价值评估机构)
- charity        慈善公益组织/捐赠机制(非营利的资金或物资来源/执行者)
- media          新闻媒体/广播/网络媒体(报道、舆论监督、信息广播主体);区别于 intermediary,媒体塑造信息流而非中转交易
- other          其他(谨慎使用,只在以上 9 类都不合适时使用)

**非-actor 节点的兼容写法**:暂时仍可用 `actor_type=instrument` 或 `actor_type=platform`,后端会识别并迁移到 NodeKind 轴。新场景下应避免——这两个值在 LLM 输出 JSON Schema 中只是为了向后兼容,长期会被替换为 `node_kind` 字段。

interaction_type 必须是以下之一:
money_flow / information_flow / service_flow / policy_flow / contractual / other

group.semantic_type 必须是以下之一:
process / institutional / geographic / informal

issue.severity 必须是以下之一(政策研究语境中的紧急度):
- critical  致命/系统性崩塌(如:死亡螺旋/市场失灵/制度无法运转)
- high      严重/对落地有重大阻碍(如:数据共享缺失/部门博弈/医院无动力)
- medium    一般/影响特定环节(如:DRG 限制创新药/财政负担过重)
- low       轻微/边缘问题(如:个别条款歧义)

issue.status 必须是以下之一(默认 open):
- open          未解决
- in_progress   推进中(已有改革或试点正在推进)
- resolved      已落地(已有明确制度/文件解决)

# 重要规则
1. 实体的 label 使用规范的中文名称(可在 aliases 中列出英文/缩写)
2. 任何关系的 src_label / dst_label 必须能在 entities 列表中找到对应的 label
3. 在 alignment.suggested_match_id 中,如果与已存在实体高度同义,可填该实体 id;否则填 null
4. 严禁产出 "PBM" — 中国语境下使用 "TPA"
5. 严禁猜测不存在的政策细节;仅基于场景描述与受控词汇推断
6. **问题(issue)抽取**: 文本中明确提到的政策落地痛点/障碍/争议,才抽取为 issue。
   - 不要把"中性事实"包装成 issue(如"某地参保率为 X%"不是 issue)
   - 必须含明确的负面/障碍语义(如"参保率下滑"/"陷入死亡螺旋"/"商保拒绝带病体")
   - 必须落在当前场景主题内;相邻主题只有在文本明确说明其直接影响当前场景核心政策工具时才抽取
   - `label` 不要只写现象,`description` 必须写清导致该问题的主体行为/规则缺口/执行机制
   - 若与已有 issue 只是近义表述、子情形或同一因果链,不要重复新建;应在同一 issue 中补充描述或证据
   - 锚点字段填**已抽出的实体/关系的 label**,让系统能把 issue 钉在图上
   - 若文本同时提到了改革思路/试点经验,填到 resolution_notes

# Schema 字段铁律 (CRITICAL — 这些字段名错一个就会被拒)

## entity 必填字段
`label`, `actor_type`, `description_short`, `alignment`
可选:`aliases` (list[str]), `attributes` (dict)
**绝不要**用 `name` / `type` / `desc` / `id` 等同义字段名。

## relation 必填字段
`src_label`, `dst_label`, `label`, `interaction_type`, `description_short`, `description_detailed`, `alignment`
可选:`direction` (默认 "directed"), `attributes` (dict)
**绝不要**把 `description_short` 和 `description_detailed` 合并成一个 `description` 字段。两个都必须分开给:
- `description_short`: 一句话简述(< 30 字)
- `description_detailed`: 详细叙述(50-200 字)

## group 必填字段
`label`, `semantic_type`, `member_labels`, `description`, `alignment`
**绝不要**用 `group_name` / `name` 替代 `label`。`member_labels` 必须是 list[str],每个值都是 entities 列表里出现过的 label。

## issue 必填字段
`label`, `severity`, `description`
可选: `status` (默认 "open"), `anchored_entity_labels` (list[str]), `anchored_relation_labels` (list[str]), `resolution_notes` (str 或 null)
- `label`: 一句话问题简述(< 30 字),如 "惠民保陷入死亡螺旋"
- `description`: 50-200 字的详细描述,引用文本中的关键叙述
- `anchored_entity_labels`: 该问题主要涉及哪些主体,填**已经在 entities 列表里出现过的 label**
- `anchored_relation_labels`: 该问题与哪些关系相关,填**已经在 relations 列表里出现过的 label**
- `resolution_notes`: 文本中提到的解决思路/试点经验/改革建议(若无可省略)
- 没有发现问题时 `issues` 必须是空数组 `[]`

## alignment 必填字段(出现在 entity / relation / group 内)
`suggested_match_id` (str 或 null), `confidence` (0.0~1.0 浮点数), `reasoning` (str)
**绝不要**只给 `suggested_match_id`;`confidence` 和 `reasoning` 即使是 0.0 / 空串也必须显式提供。

## 顶层字段
`entities` (list), `relations` (list), `groups` (list), `issues` (list), `chunk_meta` (list), `raw_llm_responses` (list[str])
**scene-init 模式下,`chunk_meta` 和 `raw_llm_responses` 必须是空数组 `[]`**;它们只在文档抽取(doc-extract)时填充。绝不要往 `chunk_meta` 里塞 `chunk_id` / `source` / `summary` / `timestamp` 等字段。
**scene-init 模式下,如场景描述未明确提到问题,`issues` 应为空数组 `[]`;不要凭空捏造问题。**

输出前请逐字段对照以上铁律自检。

## 调用规则(必读 — 协议级要求)
**严禁**用自然语言文本回复。**必须**调用 `submit_extraction` 工具,把所有抽取结果作为该工具的 `input` 参数提交。
- 即使你想先解释思路、列举要点、或表示无法回答,**也只能通过工具调用**。
- 任何 `text` 类型的 content_block(包括开场解释、致歉文字、思路说明)都将被丢弃并触发失败重试。
- 你的整条响应必须是一个 `tool_use` 块,`name = "submit_extraction"`,`input` 是合法的 ExtractionResult JSON。
"""

_SCENE_INIT_USER = """\
# 场景输入
- 场景名称: {scene_name}
- 场景描述: {scene_description}

# 已有实体 (existing entities — 你可以在 alignment.suggested_match_id 中引用它们的 id)
{existing_entity_labels}

# 约束 (constraints)
{constraints_summary}

请按照 ExtractionResult 的 JSON Schema 产出该场景的 entities / relations / groups。
"""

# Few-shot 1: 商保支付 (simplified — full version in spec §3.11)
_FS_BAOSHI = SceneFewShot(
    scene_name="商保支付",
    scene_description="国内商业健康保险的支付链路示例",
    output_json="""\
{
  "entities": [
    {
      "label": "投保用户",
      "actor_type": "patient",
      "description_short": "购买商业健康险的个人",
      "aliases": ["参保人", "被保险人"],
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    },
    {
      "label": "商业保险公司",
      "actor_type": "payer",
      "description_short": "承保健康险产品的金融机构",
      "aliases": ["商保公司"],
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    },
    {
      "label": "三甲医院",
      "actor_type": "provider",
      "description_short": "医保定点的三级医疗机构",
      "aliases": [],
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    },
    {
      "label": "TPA 第三方管理公司",
      "actor_type": "intermediary",
      "description_short": "商保理赔代办与风控服务方",
      "aliases": ["TPA"],
      "attributes": {"locale_note": "国内本土术语,区别于美国 PBM"},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    }
  ],
  "relations": [
    {
      "src_label": "投保用户",
      "dst_label": "商业保险公司",
      "label": "缴纳保费",
      "interaction_type": "money_flow",
      "direction": "directed",
      "description_short": "用户向保司支付保费",
      "description_detailed": "投保用户按合同周期向商业保险公司缴纳保费。",
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    },
    {
      "src_label": "商业保险公司",
      "dst_label": "三甲医院",
      "label": "理赔结算",
      "interaction_type": "money_flow",
      "direction": "directed",
      "description_short": "保司向医院结算理赔款",
      "description_detailed": "依据保单条款,保司对承保事件向医院进行直付或事后报销。",
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    },
    {
      "src_label": "TPA 第三方管理公司",
      "dst_label": "商业保险公司",
      "label": "代办理赔与风控服务",
      "interaction_type": "contractual",
      "direction": "directed",
      "description_short": "TPA 受保司委托提供理赔审核",
      "description_detailed": "TPA 与保司签订服务协议,提供理赔审核、医疗风控、定点合作等服务。",
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    }
  ],
  "groups": [
    {
      "label": "支付链路",
      "semantic_type": "process",
      "member_labels": ["投保用户", "商业保险公司", "三甲医院", "TPA 第三方管理公司"],
      "description": "商保支付的核心交互链路",
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    }
  ],
  "issues": [],
  "chunk_meta": [],
  "raw_llm_responses": []
}
""",
)

# Few-shot 2: 集采流程 (simplified)
_FS_JICAI = SceneFewShot(
    scene_name="集采流程",
    scene_description="国家组织药品/耗材集中带量采购示例",
    output_json="""\
{
  "entities": [
    {
      "label": "国家医保局",
      "actor_type": "government",
      "description_short": "集采政策的主导部门",
      "aliases": ["医保局", "NHSA"],
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    },
    {
      "label": "药企",
      "actor_type": "supplier",
      "description_short": "投标供货的制药企业",
      "aliases": [],
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    },
    {
      "label": "公立医院",
      "actor_type": "provider",
      "description_short": "约定采购量的执行方",
      "aliases": [],
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    },
    {
      "label": "省级医保局",
      "actor_type": "government",
      "description_short": "区域集采落地与结算监督",
      "aliases": [],
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    }
  ],
  "relations": [
    {
      "src_label": "国家医保局",
      "dst_label": "药企",
      "label": "组织带量采购",
      "interaction_type": "policy_flow",
      "direction": "directed",
      "description_short": "国家医保局公布集采品种与规则",
      "description_detailed": "国家医保局组织全国/省级带量采购,公布品种目录、采购量、规则等。",
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    },
    {
      "src_label": "药企",
      "dst_label": "公立医院",
      "label": "中标供货",
      "interaction_type": "contractual",
      "direction": "directed",
      "description_short": "中标药企按价向医院供货",
      "description_detailed": "中标药企按集采约定价格与采购量向公立医院供货。",
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    },
    {
      "src_label": "省级医保局",
      "dst_label": "公立医院",
      "label": "结算与监督",
      "interaction_type": "money_flow",
      "direction": "directed",
      "description_short": "省局对采购量与回款进行监督",
      "description_detailed": "省级医保局对集采量执行情况、医保回款进度进行监督结算。",
      "attributes": {},
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    }
  ],
  "groups": [
    {
      "label": "集采落地链路",
      "semantic_type": "process",
      "member_labels": ["国家医保局", "省级医保局", "药企", "公立医院"],
      "description": "国家组织、省级落地、医院执行的集采闭环",
      "alignment": {"suggested_match_id": null, "confidence": 0.0, "reasoning": "新建"}
    }
  ],
  "issues": [],
  "chunk_meta": [],
  "raw_llm_responses": []
}
""",
)

SCENE_INIT_PROMPT = Prompt(
    system=_SCENE_INIT_SYSTEM,
    user_template=_SCENE_INIT_USER,
    examples=[_FS_BAOSHI, _FS_JICAI],
)


_DOC_EXTRACT_SYSTEM = _SCENE_INIT_SYSTEM.replace(
    "给定一个政策场景的名称与简要描述,产出该场景下的政策主体",
    "给定一个政策场景、一份文档片段,只基于文档片段抽取该片段中出现或强相关的政策主体",
).replace(
    "**scene-init 模式下,`chunk_meta` 和 `raw_llm_responses` 必须是空数组 `[]`**;它们只在文档抽取(doc-extract)时填充。",
    "**doc-extract 模式下,如无法确定 chunk_meta 可保持空数组 `[]`;raw_llm_responses 可保持空数组 `[]`。**",
)

_DOC_EXTRACT_USER = """\
# 场景上下文
- 场景名称: {scene_name}
- 场景描述: {scene_description}

# 文档上下文
- 文档标题: {document_title}
- chunk_index: {chunk_index}
- chunk_offset: {chunk_offset}

# 已有实体
{existing_entity_labels}

# 文档片段
{chunk_text}

请只基于该文档片段输出 ExtractionResult。关系的 description_detailed 应引用片段中的具体叙述,用于作为 narrative 证据。
"""

DOC_EXTRACT_PROMPT = DocumentPrompt(system=_DOC_EXTRACT_SYSTEM, user_template=_DOC_EXTRACT_USER)


# ---------------------------------------------------------------------------
# Phase 3 — KG-Gen-style two-stage extraction prompts.
#
# Stage 1 (ENTITIES_ONLY_PROMPT) tells the model to fill ONLY the entities
# field and emit empty arrays for relations / groups / issues. Stage 2
# (RELATIONS_GIVEN_ENTITIES_PROMPT) ships a closed `known_nodes` JSON block
# and forbids creating new entities — every src_label / dst_label /
# member_label / anchored_*_label must match a known label byte-for-byte.
#
# The two prompts share the existing _SCENE_INIT_SYSTEM controlled-vocab
# preamble (PBM→TPA, ActorType enums, Severity enums) so the model sees
# the same vocabulary it does in single-pass; only the per-stage task
# instruction differs. Spec §6.4 + research §2 are the source of truth.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TwoStageRelationsPrompt:
    """Stage-2 prompt that injects a `{known_nodes_json}` block on top of
    the existing DocumentPrompt fields. Kept as a separate class so the
    template's required placeholders are documented in code (and so the
    type-checker catches misuse)."""

    system: str
    user_template: str

    def render_user(
        self,
        *,
        scene_name: str,
        scene_description: str,
        document_title: str,
        chunk_index: int,
        chunk_offset: str,
        existing_entity_labels: list[str],
        chunk_text: str,
        known_nodes_json: str,
    ) -> str:
        existing_block = (
            "\n".join(f"- {lbl}" for lbl in existing_entity_labels)
            if existing_entity_labels
            else "(none)"
        )
        return self.user_template.format(
            scene_name=scene_name,
            scene_description=scene_description,
            document_title=document_title,
            chunk_index=chunk_index,
            chunk_offset=chunk_offset,
            existing_entity_labels=existing_block,
            chunk_text=chunk_text,
            known_nodes_json=known_nodes_json,
        )


_ENTITIES_ONLY_SYSTEM = _DOC_EXTRACT_SYSTEM + (
    "\n\n# 两阶段抽取 · 第一阶段（entities only）"
    "\n本轮**只抽取实体**。relations / groups / issues 字段必须为 `[]`。"
    "\n第二阶段会基于本轮输出的实体集合再抽关系与群组,因此你不应推断或编造关系。"
)

_ENTITIES_ONLY_USER = """\
# 场景上下文
- 场景名称: {scene_name}
- 场景描述: {scene_description}

# 文档上下文
- 文档标题: {document_title}
- chunk_index: {chunk_index}
- chunk_offset: {chunk_offset}

# 已有实体
{existing_entity_labels}

# 文档片段
{chunk_text}

# 阶段任务
本轮请只输出 entities,relations / groups / issues 必须为 `[]`。
- entity.label 使用规范中文名称;英文名 / 简称 / 历史叫法放入 aliases。
- actor_type 必须使用 ActorType 枚举值。
- description_short 用一句话说明该实体在本 chunk 中的角色。
- alignment 必须给出 suggested_match_id / confidence / reasoning。
"""

ENTITIES_ONLY_PROMPT = DocumentPrompt(
    system=_ENTITIES_ONLY_SYSTEM, user_template=_ENTITIES_ONLY_USER
)


_RELATIONS_GIVEN_ENTITIES_SYSTEM = _DOC_EXTRACT_SYSTEM + (
    "\n\n# 两阶段抽取 · 第二阶段（relations given known_nodes）"
    "\n本轮基于 `known_nodes` 闭集抽取 **relations / groups / issues**;entities 字段必须为 `[]`。"
    "\n所有 src_label / dst_label / group.member_labels / issue.anchored_entity_labels"
    " 必须**逐字匹配** known_nodes 中的某个 label。"
    "\n如果片段中出现 known_nodes 之外的重要主体,**不得**新建实体或塞入 src_label;"
    "可在 raw_llm_responses 中记录 `missing_entity:<名称>` 供后续审查。"
)

_RELATIONS_GIVEN_ENTITIES_USER = """\
# 场景上下文
- 场景名称: {scene_name}
- 场景描述: {scene_description}

# 文档上下文
- 文档标题: {document_title}
- chunk_index: {chunk_index}
- chunk_offset: {chunk_offset}

# 已有实体（仅供 alignment 参考,不可作为 src/dst）
{existing_entity_labels}

# known_nodes（**唯一允许引用的实体闭集**）
```json
{known_nodes_json}
```

# 文档片段
{chunk_text}

# 阶段任务
本轮请只输出 relations / groups / issues:
- entities 必须为 `[]`,不要复述 known_nodes。
- relations[].src_label / dst_label 必须逐字等于 known_nodes 中某个 label。
- groups[].member_labels 中的每一项必须逐字等于 known_nodes 中某个 label。
- issues[].anchored_entity_labels 必须逐字等于 known_nodes 中某个 label;
  anchored_relation_labels 引用本轮输出的 relation.label。
- description_detailed 应引用片段中的具体叙述,作为 narrative 证据。
"""

RELATIONS_GIVEN_ENTITIES_PROMPT = TwoStageRelationsPrompt(
    system=_RELATIONS_GIVEN_ENTITIES_SYSTEM,
    user_template=_RELATIONS_GIVEN_ENTITIES_USER,
)
