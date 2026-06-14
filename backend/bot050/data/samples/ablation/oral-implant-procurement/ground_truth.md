# Ground Truth — 口腔种植体省际联盟集采（LM-OI-2022-1）

| Field | Value |
|---|---|
| Source | `source.md` ← `samples/《口腔种植体系统省际联盟集中带量采购文件（LM-OI-2022-1）》.pdf` |
| Doc id | LM-OI-2022-1 |
| Doc date | 2022-12 |
| Annotated by | claude (draft) → maintainer (review) |
| Date | 2026-05-10 |
| Strategy | Salient core only — 集采主体 / 当事人 / 拟中选机制 / 协议执行 / 平台 / 失信约束 / 产品类别 |
| Counts | 25 entities · 20 relations · 4 groups · 4 issues |
| Cross-ref check | ✅ all relation src/dst, group members, issue anchors resolve to entities |
| Source noise note | 4220 行 PDF 含大量价格表 / 申报材料样表 / 联盟各地区采购量明细 — 标注只覆盖政策语义骨架（不抽具体公司名 / 单价数字） |

---

## Entities (25)

### Actors (10)

| # | label | actor_type | description_short | aliases |
|---|---|---|---|---|
| 1 | 口腔种植体系统省际联盟 | association | 由四川等多省/区/市医保部门组成的口腔种植体省际集采联盟 | 省际联盟, 口腔种植体省际联盟 |
| 2 | 省际联盟集中带量采购办公室 | intermediary | 省际联盟下设集采操作机构（联采办） | 省际联盟联采办, 联采办 |
| 3 | 四川省医疗保障局 | government | 联采办主办省份医保部门，公示渠道与政务交易服务中心承办方 | 四川省医保局 |
| 4 | 联盟地区医保部门 | government | 联盟各省/区/市医保部门，落地中选结果、监督质量供应使用与回款 | 各省医保部门, 联盟成员省医保部门 |
| 5 | 国家医保局 | government | 通过医药价格和招采信用评价制度、全国失信名单影响集采主体资格 | 国家医疗保障局 |
| 6 | 医疗机构 | provider | 报送采购需求量、签订采购协议、优先使用中选产品的临床终端 | 定点医疗机构, 参加本次集中带量采购的医疗机构 |
| 7 | 申报企业 | supplier | 代表医疗器械注册人参与本次集采申报报价的企业 | 代理人, 代理申报企业 |
| 8 | 医疗器械注册人 | supplier | 口腔种植体产品的法定注册责任主体（含境内外注册人） | 注册人 |
| 9 | 配送企业 | supplier | 中选后承担中选产品配送至医疗机构的供应链企业 | — |
| 10 | 参保患者 | patient | 口腔种植牙服务的最终接受方，因集采降价而受益 | 患者 |

### Instruments (13)

| # | label | actor_type | description_short |
|---|---|---|---|
| 11 | 口腔种植体系统集中带量采购 | instrument | 本次省际联盟主导的口腔种植体集采项目（LM-OI-2022-1） |
| 12 | 集中带量采购协议 | instrument | 中选企业与医疗机构签订的量价挂钩采购协议 |
| 13 | 中选价格 | instrument | 拟中选企业最终确定的产品系统采购单价 |
| 14 | 协议采购量 | instrument | 采购周期内医疗机构每年向中选企业承诺的最低采购数量 |
| 15 | 意向采购量 | instrument | 首年集采按医疗机构报量×90% 测算的意向需求量 |
| 16 | 最高有效申报价 | instrument | 本次集采产品系统的最高申报价上限（2380 元/套） |
| 17 | 采购周期 | instrument | 本次集采约定的采购协议有效期（3 年） |
| 18 | 竞价单元 | instrument | 依据采购需求量与供应能力划分的 A、B 两个竞价分组 |
| 19 | 拟中选规则 | instrument | 甲类拟中选（规则一）+ 乙类拟中选（规则二）的双轨拟中选机制 |
| 20 | 招采信用评价制度 | instrument | 国家医保局主导的医药价格和招采信用评价制度 |
| 21 | 全国医药价格和招采失信企业风险警示名单 | instrument | 全国失信企业名单，列名企业参与本次集采资格受限 |
| 22 | 四级纯钛种植体产品系统 | instrument | 本次集采两个产品系统类别之一（材质：四级纯钛） |
| 23 | 钛合金种植体产品系统 | instrument | 本次集采两个产品系统类别之二（材质：钛合金） |

### Platforms (2)

| # | label | actor_type | description_short |
|---|---|---|---|
| 24 | 四川省药械集中采购及医药价格监管平台 | platform | 本次集采公告 / 拟中选结果 / 信息维护的省级数字平台（cyxzbcg.cn） |
| 25 | 四川省医疗保障局网站 | platform | 拟中选结果公示与复核申请受理的省级官网渠道 |

> **Note**: `actor_type=association/instrument/platform` 是 BOT050 受控词汇覆盖范围。此次首次出现 `association`（省际联盟），打中 NodeKind=actor 下的 association 子类。

---

## Relations (20)

| # | src → dst | label | interaction_type |
|---|---|---|---|
| 1 | 口腔种植体系统省际联盟 → 省际联盟集中带量采购办公室 | 设立联采办 | policy_flow |
| 2 | 四川省医疗保障局 → 省际联盟集中带量采购办公室 | 承办联采办 | policy_flow |
| 3 | 联盟地区医保部门 → 省际联盟集中带量采购办公室 | 联合委托 | policy_flow |
| 4 | 省际联盟集中带量采购办公室 → 申报企业 | 组织申报与公开 | information_flow |
| 5 | 申报企业 → 省际联盟集中带量采购办公室 | 递交申报材料并报价 | information_flow |
| 6 | 医疗器械注册人 → 申报企业 | 授权代理申报 | contractual |
| 7 | 医疗机构 → 省际联盟集中带量采购办公室 | 报送首年采购需求量 | information_flow |
| 8 | 医疗机构 → 集中带量采购协议 | 签订并执行协议 | contractual |
| 9 | 申报企业 → 集中带量采购协议 | 中选后签订协议 | contractual |
| 10 | 申报企业 → 配送企业 | 发送中选产品 | service_flow |
| 11 | 配送企业 → 医疗机构 | 配送中选产品 | service_flow |
| 12 | 拟中选规则 → 申报企业 | 确定甲乙类拟中选资格 | policy_flow |
| 13 | 竞价单元 → 申报企业 | 分组竞价 | policy_flow |
| 14 | 协议采购量 → 申报企业 | 量价挂钩供应义务 | contractual |
| 15 | 中选价格 → 医疗机构 | 采购结算价 | money_flow |
| 16 | 招采信用评价制度 → 医疗器械注册人 | 失信等级影响排名 | policy_flow |
| 17 | 全国医药价格和招采失信企业风险警示名单 → 申报企业 | 列名影响参与资格 | policy_flow |
| 18 | 四川省药械集中采购及医药价格监管平台 → 申报企业 | 拟中选结果公开与维护 | information_flow |
| 19 | 联盟地区医保部门 → 申报企业 | 监督质量供应回款 | contractual |
| 20 | 医疗机构 → 参保患者 | 提供口腔种植服务 | service_flow |

---

## Groups (4)

| label | semantic_type | members |
|---|---|---|
| 口腔种植体集采主导机构 | institutional | 国家医保局 / 口腔种植体系统省际联盟 / 省际联盟集中带量采购办公室 / 四川省医疗保障局 / 联盟地区医保部门 |
| 集采当事人 | institutional | 申报企业 / 医疗器械注册人 / 医疗机构 / 配送企业 |
| 拟中选竞价机制 | process | 竞价单元 / 拟中选规则 / 招采信用评价制度 / 全国医药价格和招采失信企业风险警示名单 / 中选价格 / 最高有效申报价 |
| 集采执行流程 | process | 意向采购量 / 协议采购量 / 集中带量采购协议 / 采购周期 / 四级纯钛种植体产品系统 / 钛合金种植体产品系统 |

---

## Issues (4)

| label | severity | status | anchored entities |
|---|---|---|---|
| 失信等级评定的省际数据互通复杂 | medium | in_progress | 招采信用评价制度 / 医疗器械注册人 / 全国失信名单 |
| 配件包不计入协议采购量监管难 | medium | open | 协议采购量 / 集中带量采购协议 / 四级纯钛 / 钛合金种植体产品系统 |
| 关联关系医疗器械注册人占用名额规则模糊 | high | open | 拟中选规则 / 医疗器械注册人 / 申报企业 |
| 不可抗力条款下采购协议履行风险 | medium | in_progress | 集中带量采购协议 / 采购周期 / 申报企业 |

---

## Review checklist

请逐条勾选或修改：

- [ ] **Actors #1-10**: 是否准确？特别注意：
  - "省际联盟" 标 `association` 而非 `government / intermediary` 是否合理？（联盟是 8 省医保部门组成的协作机制，按 ActorType.ASSOCIATION 语义匹配）
  - "四川省医疗保障局"独立列出（作为承办方）+ "联盟地区医保部门"作为整体，是否合适？还是应该全部归并成"联盟成员省医保部门"？
  - "申报企业 vs 医疗器械注册人"的拆分（代理 vs 法定责任主体）是否符合 BOT050 的 supplier 颗粒度？
- [ ] **Instruments #11-23**: 13 个 instrument 是否过多？是否需要把"竞价单元 / 拟中选规则 / 招采信用评价制度"合并成一个"集采评价机制"？还是保持当前细分？
- [ ] **Platforms #24-25**: 平台 vs 网站两者并列是否合适？两者实际是同一渠道的不同露出（一个是官方网站、一个是交易平台）。
- [ ] **Relations**: src/dst 三元组是否准确？interaction_type 选择是否合适？特别：
  - #16 失信评价 → 注册人用 `policy_flow` 是否合适？还是用 `other`？
  - #18 平台 → 申报企业用 `information_flow` 是否合适？
- [ ] **Groups**: 4 个 group 是否合理？是否需要 geographic group（联盟覆盖省份地理）？
- [ ] **Issues**: 4 个 issue 是否反映文档实际反映的问题？
  - #2 "配件包不计入协议采购量"是事实陈述还是问题？是否应该删？
  - #3 "关联关系规则模糊"是政策实操难点，符合 issue 语义。
- [ ] **遗漏的核心节点**：你认为应该标但我没标的？例如：
  - "采购协议甲方 / 乙方"作为独立 instrument？
  - "复核申请"作为独立 instrument？
  - 具体 9 家中选企业 / 具体单价？— 标注策略是不抽具体值，但你可能希望把"中选企业"作为 group 或 attribute。
- [ ] **多标的节点**：你认为应该删的？

---

## 标注差异 vs 前两份

| 维度 | payment-standard | nrdl-2025 | oral-implant |
|---|---|---|---|
| Entities | 25 | 26 | 25 |
| `actor_type` 值数 | 7 | 8（+payer） | 8（+association, -payer） |
| Relations | 19 | 20 | 20 |
| Groups | 4 (institutional×2 / process×2) | 4 (institutional×2 / process×2) | 4 (institutional×2 / process×2) |
| Issues | 4 | 4 | 4 |
| 文档体量 | 142 行 docx 政策汇编 | 173 行通知 | 4220 行招采文件（结构化噪声大） |
| 抽取风格 | 时间线政策事件 | 政策衔接机制 | 操作合同条款 |

3 份累计已覆盖：
- ActorType: 9/12（government / payer / provider / supplier / patient / intermediary / platform / association / instrument）剩 charity / media / other 不出现是合理的（政策文献不需要）
- EdgeType: 5/6（除 `other`）— LLM 也基本不会用 other
- GroupSemanticType: 2/4（institutional / process）— 政策文献本身缺 geographic / informal 自然语义
- Severity: 2/4（high / medium）— 政策文献的 issue 不会到 critical / low

校准通过后我就不再标注了，等你补 2 份（总共 6 份 reference）。Phase 3 实现解锁需要：
1. 你审完这 3 份
2. 你自补 2 份（mvp-commercial-insurance.md 已有 → 共 6 份）
3. Codex 的 KG-Gen research（已落 `docs/specs/2026-05-10-kg-gen-twostage-research.md`）
