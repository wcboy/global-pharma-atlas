# Ground Truth — NRDL 2025 + 商保创新药目录通知

| Field | Value |
|---|---|
| Source | `source.md` ← 国家医保局 人社部《关于印发国家基本医疗保险、生育保险和工伤保险药品目录及商业健康保险创新药品目录（2025年）的通知》 (医保发〔2025〕33号) |
| Doc date | 2025-12-07（执行日期 2026-01-01） |
| Annotated by | claude (draft) → maintainer (review) |
| Date | 2026-05-10 |
| Strategy | Salient core only — actors / instruments / platforms with explicit policy directives |
| Counts | 26 entities · 20 relations · 4 groups · 4 issues |
| Cross-ref check | ✅ all relation src/dst, group members, issue anchors resolve to entities |

---

## Entities (26)

### Actors (10)

| # | label | actor_type | description_short | aliases |
|---|---|---|---|---|
| 1 | 国家医疗保障局 | government | 新版药品目录与商保创新药目录的牵头印发与监管部门 | 国家医保局, 医保局 |
| 2 | 人力资源社会保障部 | government | 联合印发新版药品目录与商保创新药目录的共同主管部门 | 人社部 |
| 3 | 国家卫生健康委员会 | government | 联合医保局印发《支持创新药高质量发展的若干措施》(医保发〔2025〕16号) | 卫健委, 国家卫健委 |
| 4 | 省级医保部门 | government | 落地新版目录、调整省内支付标准、指导挂网与进院的省级主管 | 省级医保局, 省医保部门, 各省医保部门 |
| 5 | 医保经办机构 | intermediary | 医保基金支付经办、定点协议管理、特例单议组织主体 | 经办机构 |
| 6 | 定点医疗机构 | provider | 执行新版目录、配备谈判药品、组织药事会与特例单议的医疗机构 | 医保定点医疗机构, 工伤保险协议医疗机构, 工伤康复协议机构 |
| 7 | 定点零售药店 | provider | 配备谈判药品并通过电子处方中心流转双通道处方的药店 | 双通道药店, 双通道定点零售药店 |
| 8 | 医药企业 | supplier | 谈判药品 / 竞价药品 / 集采中选药品的生产经营方 | 相关药品企业, 药品生产经营者, 参与现场竞价的企业 |
| 9 | 商保机构 | payer | 依据商保创新药目录设计赔付产品的商业健康保险公司 | 商业健康保险机构, 保险公司 |
| 10 | 参保患者 | patient | 新版药品目录与商保创新药目录的最终受益与承担方 | 参保人员, 患者 |

### Instruments (12)

| # | label | actor_type | description_short |
|---|---|---|---|
| 11 | 新版药品目录 | instrument | 国家基本医疗保险、生育保险和工伤保险药品目录（2025年），2026-01-01 起执行 |
| 12 | 商保创新药目录 | instrument | 商业健康保险创新药品目录（2025年），医保基金不予支付，推荐商保参考使用 |
| 13 | 医保支付标准 | instrument | 医保基金支付药品费用结算的基准价 |
| 14 | 协议期内谈判药品 | instrument | 国家医保局通过准入谈判纳入目录、执行全国统一支付标准的药品 |
| 15 | 竞价药品 | instrument | 对同一通用名药品按竞价方式确定支付基准的药品 |
| 16 | 国家组织药品集中带量采购 | instrument | 国家级集中带量采购，中选价格作为本省支付标准 |
| 17 | 双通道管理机制 | instrument | 谈判药品定点医疗机构 + 定点零售药店双通道供应与单独支付机制（医保发〔2021〕28号） |
| 18 | 按病种付费 | instrument | 复合型医保支付方式之一；不适用病例可走特例单议 |
| 19 | 特例单议 | instrument | 对合理使用医保目录内创新药、不适合按病种支付的病例进行个案评议 |
| 20 | 普惠型商业健康保险 | instrument | 多层次医疗保障体系内的普惠型商保产品 |
| 21 | 医疗互助 | instrument | 多层次医疗保障体系参考使用商保创新药目录的互助机制 |
| 22 | 一站式结算 | instrument | 医保 / 工伤 / 商保一站式结算（鼓励有条件地区探索） |

### Platforms (4)

| # | label | actor_type | description_short |
|---|---|---|---|
| 23 | 省级药品集中采购平台 | platform | 省级药品挂网、采购、交易、结算的数字化平台 |
| 24 | 电子处方中心 | platform | 双通道药品处方流转的全流程监管平台 |
| 25 | 医保药品云平台 | platform | 支持有条件地区接入商保创新药目录药品配备情况的云平台 |
| 26 | 智能监管子系统 | platform | 与药品编码数据库对接、用于费用审核与基金监管的子系统 |

> **Note**: `actor_type=instrument / platform` 是 BOT050 当前 schema 的兼容写法（NodeKind axis 还没进 ExtractedEntity），对应 `bot050/persistence/types.py:51,53`。

---

## Relations (20)

| # | src → dst | label | interaction_type |
|---|---|---|---|
| 1 | 国家医疗保障局 → 新版药品目录 | 印发并主导落地 | policy_flow |
| 2 | 人力资源社会保障部 → 新版药品目录 | 联合印发 | policy_flow |
| 3 | 国家医疗保障局 → 商保创新药目录 | 印发并推荐多层次保障使用 | policy_flow |
| 4 | 国家医疗保障局 → 协议期内谈判药品 | 确定全国统一支付标准 | policy_flow |
| 5 | 省级医保部门 → 协议期内谈判药品 | 调整本省支付标准 | policy_flow |
| 6 | 省级医保部门 → 医药企业 | 指导挂网（2025-12-31 前） | policy_flow |
| 7 | 医保经办机构 → 定点医疗机构 | 签订协议管理 | contractual |
| 8 | 省级医保部门 → 定点医疗机构 | 推动药事会与新增药品进院（2026-02-28 前） | policy_flow |
| 9 | 定点医疗机构 → 参保患者 | 提供诊疗与目录内药品 | service_flow |
| 10 | 定点零售药店 → 参保患者 | 凭电子处方供谈判药品 | service_flow |
| 11 | 协议期内谈判药品 → 参保患者 | 全国统一支付标准结算 | money_flow |
| 12 | 竞价药品 → 参保患者 | 按支付标准基准结算（超出部分自付） | money_flow |
| 13 | 国家组织药品集中带量采购 → 医保支付标准 | 中选价格作为支付标准 | policy_flow |
| 14 | 双通道管理机制 → 定点零售药店 | 纳入双通道范围配备谈判药品 | policy_flow |
| 15 | 电子处方中心 → 定点零售药店 | 流转双通道处方 | information_flow |
| 16 | 商保机构 → 商保创新药目录 | 参考设计赔付与新产品 | information_flow |
| 17 | 商保机构 → 参保患者 | 商保创新药赔付 | money_flow |
| 18 | 商保创新药目录 → 医保经办机构 | 不予医保基金支付（不计入自费率） | policy_flow |
| 19 | 国家医疗保障局 → 一站式结算 | 鼓励有条件地区探索 | policy_flow |
| 20 | 省级医保部门 → 医保药品云平台 | 接入商保创新药配备情况 | information_flow |

---

## Groups (4)

| label | semantic_type | members |
|---|---|---|
| 创新药目录落地体系 | process | 新版药品目录 / 协议期内谈判药品 / 竞价药品 / 双通道管理机制 / 商保创新药目录 |
| 商保与基本医保衔接 | institutional | 国家医疗保障局 / 商保机构 / 商保创新药目录 / 普惠型商业健康保险 / 医疗互助 / 一站式结算 |
| 目录制定与执行主体 | institutional | 国家医疗保障局 / 人力资源社会保障部 / 省级医保部门 / 医保经办机构 / 国家卫生健康委员会 |
| 创新药供应保障链路 | process | 省级药品集中采购平台 / 定点医疗机构 / 定点零售药店 / 电子处方中心 / 双通道管理机制 / 特例单议 |

---

## Issues (4)

| label | severity | status | anchored entities |
|---|---|---|---|
| 未续约谈判药品 6 个月过渡期衔接复杂 | medium | in_progress | 协议期内谈判药品 / 医保支付标准 / 定点医疗机构 |
| 商保创新药目录与基本医保边界划定 | high | open | 商保创新药目录 / 医保经办机构 / 商保机构 / 按病种付费 |
| 商保创新药目录推动商保产品对接力度不足 | medium | open | 商保机构 / 商保创新药目录 / 普惠型商业健康保险 / 医疗互助 |
| 谈判药品挂网价高于支付标准的执行风险 | high | in_progress | 协议期内谈判药品 / 省级药品集中采购平台 / 医药企业 |

---

## Review checklist

请逐条勾选或修改：

- [ ] **Actors #1-10**: 是否准确？商保机构标 `payer` 而非 `intermediary` 是否符合你的语义（商保是 payer / 经办是 intermediary 的分工）？
- [ ] **Instruments #11-22**: 选择标 instrument 还是把"普惠型商业健康保险 / 医疗互助"展开为新 actor_type 是否更好？是否有遗漏（如：商保创新药支付标准、新增药品挂网截止时间作为独立 instrument）？
- [ ] **Platforms #23-26**: platform 用得是否符合 BOT050 语义？智能监管子系统只在源文出现 1 次（lines 85），是否应该删？
- [ ] **Relations**: src/dst 三元组是否准确？interaction_type 选择是否合适（特别注意 #18 商保创新药目录 → 医保经办机构 "不予支付" 用 policy_flow 是否合适，还是用 contractual / other）？
- [ ] **Groups**: 4 个 group 划分是否合理？是否需要 geographic / informal 类（源文未出现）？
- [ ] **Issues**: 4 个 issue 是否反映文档实际反映的问题？是否过度演绎？特别是 #3 "商保产品对接力度不足"是基于"鼓励"措辞推断的，是否保留？
- [ ] **遗漏的核心节点**：你认为应该标但我没标的 entity / relation？例如：
  - "支付范围限定" 是 instrument 还是属性？
  - "甲乙分类" 是否独立 instrument？
  - "真实世界医保综合价值评价" 是否独立 instrument？（源文 line 131 出现）
- [ ] **多标的节点**：你认为应该删的 entity / relation？

修改方式：
- 直接编辑 `ground_truth.json`（schema-validated）+ `ground_truth.md`（人审视图）
- 或在对话里告诉我"把 #N 的 X 改成 Y / 删 #N / 加一条 ..."，我代改

---

## 标注差异 vs payment-standard-compendium

| 维度 | payment-standard | nrdl-2025 | 差异原因 |
|---|---|---|---|
| Entities | 25 | 26 | 商保机构 / 商保创新药目录 / 商保 instruments 入场 |
| `actor_type` 出现的值数 | 7（无 `payer`） | 8（含 `payer`） | nrdl 是商保主场，payer = 商保机构 |
| Relations | 19 | 20 | 多了几条商保闭环 |
| Groups | 4 (institutional×2 / process×2) | 4 (institutional×2 / process×2) | 类型分布巧合一致 |
| Issues | 4 | 4 | 类似密度（动态调整 / 边界 / 协同 / 续约） |
| GroupSemanticType 覆盖 | 2/4 | 2/4 | geographic/informal 在政策类文档里很难自然出现 |

校准通过后我做 oral-implant-procurement（4220 行 pdf，需要分块读 + 抽核心）。
