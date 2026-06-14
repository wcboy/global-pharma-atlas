# Ground Truth — 医保支付标准政策汇编

| Field | Value |
|---|---|
| Source | `source.md` ← `samples/医保支付标准政策汇编.docx` |
| Annotated by | claude (draft) → maintainer (review) |
| Date | 2026-05-10 |
| Strategy | Salient core only — actors 出现 3+ 次 / instruments 显式命名 / relations 政策明文表述 |
| Counts | 25 entities · 19 relations · 4 groups · 4 issues |

---

## Entities (25)

| # | label | actor_type | description_short | aliases |
|---|---|---|---|---|
| 1 | 国务院办公厅 | government | 国务院综合协调机构，主导医改顶层设计 | 国办 |
| 2 | 国家医疗保障局 | government | 医保支付标准 / 目录 / 集采 / 谈判主管部门 | 国家医保局, 医保局 |
| 3 | 人力资源社会保障部 | government | 原医保支付管理职能在 2018 国家医保局成立前主导 | 人社部, 国家人社部 |
| 4 | 国家发展和改革委员会 | government | 原药品政府定价和价格改革主管部门 | 发改委, 发展改革委 |
| 5 | 国家卫生健康委员会 | government | 医疗机构和医务人员监管、医改协同部门 | 卫健委, 国家卫生计生委, 卫生计生委, 国家卫生健康委办公厅 |
| 6 | 省级医保部门 | government | 省级医保支付标准、集采、目录调整主管 | 省级医保局, 省医保部门 |
| 7 | 医保经办机构 | intermediary | 医保基金支付经办、定点协议管理、谈判协调 | 国家医保经办机构, 地方医保经办机构, 医保基金管理中心 |
| 8 | 公立医院 | provider | 医保支付方式改革覆盖的核心医疗机构 | — |
| 9 | 定点医疗机构 | provider | 和医保经办签订定点协议的医疗机构（含公立和社会办医） | 定点机构 |
| 10 | 零售药店 | provider | 门诊处方外流和'双通道'药品供应渠道 | 定点零售药店 |
| 11 | 医药企业 | supplier | 药品生产经营者，谈判药品和集采的供方 | 药品生产经营者, 谈判药品企业, 生产经营者 |
| 12 | 参保患者 | patient | 基本医保参保人员，自付分担方为政策受益与承担方 | 参保人员, 患者, 参保人 |
| 13 | 医保支付标准 | instrument | 医保基金支付药品费用结算的基准价 | 支付标准 |
| 14 | 国家医保药品目录 | instrument | 国家基本医疗保险、生育保险和工伤保险药品目录 | 药品目录, 医保目录, 《药品目录》 |
| 15 | 国家组织药品集中带量采购 | instrument | 招采合一、量价挂钩的国家级集中采购机制 | 国家集采, 集中带量采购, 集采, 国采 |
| 16 | 省级集中带量采购 | instrument | 省级或省际联盟开展的集中带量采购 | 省级集采, 省际联盟集采 |
| 17 | 医保准入谈判 | instrument | 国家医保局对独家品种 / 谈判药品的价格协商机制 | 医保谈判, 目录准入谈判, 国谈 |
| 18 | 仿制药质量和疗效一致性评价 | instrument | 仿制药与原研药等效性评价制度，影响支付标准分组 | 一致性评价, 过评 |
| 19 | 按病种付费 | instrument | 复合型医保支付方式之一，按疾病分组打包付费 | 按疾病诊断相关分组付费, DRG |
| 20 | 按人头付费 | instrument | 复合型医保支付方式之一 | — |
| 21 | 甲类药品 | instrument | 按支付标准全额纳入分担的药品类别 | — |
| 22 | 乙类药品 | instrument | 需先自付一定比例后再分担的药品类别 | — |
| 23 | 麻醉药品和第一类精神药品 | instrument | 执行政府定价的特殊药品类别，支付标准按政府定价确定 | 麻精药品, 麻醉药品, 第一类精神药品 |
| 24 | 省级招标采购平台 | platform | 招标 / 采购 / 交易 / 结算 / 监督一体化的省级集采基础设施 | — |
| 25 | 异地就医直接结算系统 | platform | 符合转诊规定的异地住院费用直接结算的全国联网系统 | 全国医保信息联网, 医保信息联网 |

> **Note**: `actor_type=instrument / platform` 是 BOT050 当前 schema 的兼容写法 (NodeKind axis 还没进 ExtractedEntity)，对应 `bot050/persistence/types.py:51, 53`。新 NodeKind refactor 落地后这两类会迁移到 `node_kind` 字段。

---

## Relations (20)

| # | src → dst | label | interaction_type |
|---|---|---|---|
| 1 | 国务院办公厅 → 国家医疗保障局 | 印发支付方式改革指导意见 | policy_flow |
| 2 | 国家医疗保障局 → 医药企业 | 开展医保准入谈判 | contractual |
| 3 | 国家医疗保障局 → 国家医保药品目录 | 动态调整目录 | policy_flow |
| 4 | 国家组织药品集中带量采购 → 医保支付标准 | 确定支付标准基准 | policy_flow |
| 5 | 医保支付标准 → 参保患者 | 界定患者自付边界 | money_flow |
| 6 | 医保经办机构 → 定点医疗机构 | 签订协议管理 | contractual |
| 7 | 医保经办机构 → 医药企业 | 推进医保基金直接结算 | money_flow |
| 8 | 公立医院 → 参保患者 | 提供诊疗服务 | service_flow |
| 9 | 公立医院 → 按病种付费 | 执行支付方式 | policy_flow |
| 10 | 省级医保部门 → 医保支付标准 | 调整地方支付标准 | policy_flow |
| 11 | 省级医保部门 → 省级集中带量采购 | 组织省级集采 | contractual |
| 12 | 仿制药质量和疗效一致性评价 → 医保支付标准 | 决定分组适用支付标准 | policy_flow |
| 13 | 国家医疗保障局 → 省级招标采购平台 | 推动平台一体化建设 | policy_flow |
| 14 | 国家医疗保障局 → 异地就医直接结算系统 | 推进全国联网 | information_flow |
| 15 | 麻醉药品和第一类精神药品 → 医保支付标准 | 按政府定价确定支付标准 | policy_flow |
| 16 | 甲类药品 → 参保患者 | 按支付标准全额分担 | money_flow |
| 17 | 乙类药品 → 参保患者 | 先自付再分担 | money_flow |
| 18 | 国家医疗保障局 → 国家组织药品集中带量采购 | 组织国家集采 | policy_flow |
| 19 | 零售药店 → 参保患者 | 凭处方供药 | service_flow |

> 第 19 条是相对低频的关系（处方外流 / 双通道），但它代表零售药店在医保闭环里的功能，保留作为 ablation 的 long-tail 校准点。

---

## Groups (4)

| label | semantic_type | members |
|---|---|---|
| 医保支付标准协同闭环 | process | 国家集采 / 医保谈判 / 医保支付标准 / 医保药品目录 / 一致性评价 |
| 医保支付方式改革 | institutional | 按病种付费 / 按人头付费 / 公立医院 / 医保经办机构 |
| 医保监管主体 | institutional | 国办 / 医保局 / 人社部 / 发改委 / 卫健委 / 省级医保部门 |
| 支付标准接受方 | process | 甲类 / 乙类 / 麻精 / 参保患者 |

---

## Issues (4)

| label | severity | status | anchored entities |
|---|---|---|---|
| 支付标准动态调整滞后 | medium | in_progress | 医保支付标准, 省级医保部门 |
| 未过评仿制药支付标准悬空 | medium | in_progress | 一致性评价, 医保支付标准 |
| 省际联盟集采支付标准协同复杂 | high | open | 省级集中带量采购, 省级医保部门, 医保支付标准 |
| 谈判药品续约规则复杂度高 | medium | in_progress | 医保准入谈判, 医保支付标准, 国家医保局, 医药企业 |

---

## Review checklist

请逐条勾选或修改：

- [ ] **Entities #1-12 (actors)**: 角色 / actor_type 是否准确？aliases 是否覆盖文中所有变体？
- [ ] **Entities #13-23 (instruments)**: 选择标 instrument 而非展开成多个子类是否合理？是否有遗漏（如：DIP 按病种分值付费 / 双通道管理 / 价格谈判机制）？
- [ ] **Entities #24-25 (platforms)**: platform 用得是否符合 BOT050 语义（数字基础设施 / 业务平台）？
- [ ] **Relations**: src/dst 三元组是否准确？interaction_type 选择是否符合 EdgeType 语义（money / information / service / policy / contractual / other）？
- [ ] **Groups**: 4 个 group 划分是否合理？是否需要更多（如"集采链路 process"）？
- [ ] **Issues**: 4 个 issue 是否反映文档实际反映的问题？severity / status 是否需要调整？
- [ ] **遗漏的核心节点**：你认为应该标但我没标的 entity / relation？
- [ ] **多标的节点**：你认为应该删的 entity / relation？

修改方式：
- 直接编辑 `ground_truth.json`（schema-validated）+ `ground_truth.md`（人审视图）
- 或在对话里告诉我 "把 #N 的 X 改成 Y / 删 #N / 加一条 ..."，我代改

校准通过后我并行做 oral-implant-procurement 和 nrdl-2025-commercial-innovative-drug-list 两份。
