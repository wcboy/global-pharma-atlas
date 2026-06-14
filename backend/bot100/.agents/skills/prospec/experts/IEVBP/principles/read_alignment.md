# IEVBP × READ 方法学对齐 (Pipeline-Level Alignment)

> **版本**: v1.0 (2026-05-14)
> **适用 IEVBP 版本**: v4.2
> **配套修订文件**: `pipeline.json` (read_phase 元数据)、`criteria.json` (E5-K7..K10)、`council/E{1..5}_*.md` (角色卡 READ 职责声明)
> **论文回写位置**: `05_Drafts/chapters_v4/chapter_5_case_implementation.md` §5.1.4

---

## 0. Attribution (必读)

READ 流程**不是 IEVBP 的原创原则**, 而是 IEVBP 内化的成熟政策文献分析方法学。所有引用 READ 的产物 (角色卡声明、E5 验收报告、final_report.md 方法学小节、论文 §5.1.4) 必须保留以下出处：

> Dalglish S L, Khalid H, McMahon S A. **Document analysis in health policy research: the READ approach** [J]. *Health Policy and Planning*, 2020, 35(10): 1424–1431. DOI: 10.1093/heapol/czaa064.

本论文在 `chapter_2_literature.md` 第 9 行、第 149 行已把 READ 作为"政策文献研究方法学的成熟先例"引述, 与 ProSpec 协议化思路对照。本工程层文档把 READ 进一步显化为 IEVBP pipeline 的元数据声明与 E5 Supervisor 的验收维度, 但 READ 四步本身仍归属 Dalglish 等学者; IEVBP 仅做"工程化落地", 不主张原创。

---

## 1. 为什么内化 READ

| 动机 | 说明 |
|------|------|
| **方法学透明** | reviewer 阅读 IEVBP 产物 (final_report.md, eval_S{n}.md) 时, 可借 READ 四步快速定位"这套 pipeline 在政策文献研究方法学谱系中的位置" |
| **验收可锚定** | E5 Supervisor 既有的 K1-K6 是知识增强检查 (反模式、参数合规、温度限度等), 偏 "局部产物质量"; READ 提供横跨 stage 的 "方法学流程合规性" 维度, 与 K1-K6 互补 |
| **降低 reviewer 摩擦** | Dalglish 2020 在 Health Policy and Planning 已积累引用, 把 IEVBP 显式映射到 READ 比独自论证 "我们的流程合理" 更经济 |
| **同源呼应** | ProSpec 协议化思路与 READ "把研究者隐性能力显化为步骤序列" 的初衷同源, 二者并陈可强化论文 §2 → §5.1 → §4 的内在一致性 |

**不内化 READ 的代价**: 既有 IEVBP pipeline 已有方法学合规性 (S0-C5 假设三类、S3-C5 policy_facts 交叉、S5-C5 β₁ 探针、S7-C4 HAC 对称披露), 但这些 criteria 都是"产物质量"维度。审稿人若问"你们这套流程在政策文献研究方法学谱系里是哪个传统", 答案散落在 7 个 stage 里, 不易复述。READ 提供一个 4-bucket 的"叙事手柄"。

---

## 2. READ 四步 ↔ IEVBP 9 stage 映射 (4-bucket 粗粒度)

| READ 字母 | Dalglish 原文步骤 | 含义 | IEVBP Stages | Council 角色 |
|----------|------------------|-----|--------------|-------------|
| **R** | Ready materials | 材料准备: 入选/排除标准、来源选择、材料收集、原始材料标准化 | S0_SCOPE_CONFIRMATION + S1_SCRAPING + S2_CLEANING | E1 (S0) + E2 (S1,S2) |
| **E** | Extract data | 数据抽取: 用预定义 codebook 把原始材料转为结构化数据 + 时序事件 | S3_LLM_EXTRACTION + S3.5_POLICY_TIMELINE | E2 (S3) + E3 (S3.5) |
| **A** | Analyse data | 数据分析: 整合为分析底座、按既定框架估计政策效应、可视化诊断 | S4_DATABASE_CONSTRUCTION + S5_ITS_MODELING + S6_VISUALIZATION | E3 (S4) + E4 (S5,S6) |
| **D** | Distil findings | 要点萃取: 把分析归纳为发现、回到原始证据、显式陈述局限性 | S7_REPORT | E4 (S7) |

**stage 总数**: 9 (S0, S1, S2, S3, S3.5, S4, S5, S6, S7) | **READ 字母总数**: 4 | **每个 stage 恰挂一个 READ 字母, 不允许跨字母**。

**为什么 S4 归 A 而非 E**: S4 的产物 (procurement.db + database_usage_guide.md) 已含 ITS 输入面板 (panel_data.csv) 与索引设计, 它在做 "为分析准备底座" 而非 "为分析准备原料"。READ-E 的边界是 "用 codebook 把原始材料转结构化", S3 + S3.5 完成此事; S4 已经是 "分析底座搭建", 属 READ-A 的前段。

**为什么 S0 归 R 而非独立类**: Dalglish READ-R 包含 "入选/排除标准" 与 "材料范围声明", 这正是 S0_SCOPE_CONFIRMATION 的核心 (scope_report.md + region_list.json + hypothesis_table.csv 的 H-positive/H-null/H-agnostic 三类)。READ 没有为"研究问题确定"单设字母, S0 自然归入 R。

---

## 3. 本地化口径 (Localised Criteria)

每个字母在 IEVBP 中的"必须产物"与"不可做"清单, 是 E5 Supervisor K7-K10 验收的语义依据。

### 3.1 R — Ready materials (材料准备)

**Dalglish 原义**: 显式声明入选与排除标准; 决定材料来源类型 (官方/转发/第三方); 收集材料并保留原始版本; 把原始材料标准化为可重复处理的格式。

**IEVBP 落地**:
- **入选/排除标准事前声明**: S0 输出的 `scope_report.md` 必须明确列出政策层级 (国家/省际/省级/市级)、政策类型 (执行文/中选公告/接续文)、覆盖省份、时间窗口、关键词组合, 与排除项 (例如 "排除媒体报道转载"、"排除政策解读类二手文")。
- **来源类型分级**: S1 必须用 `decision_functions.classify_policy_source()` 给每条 URL 打 source_type 标签 (OFFICIAL_DIRECT / MUNICIPAL_FORWARDED / THIRD_PARTY_REPUBLISH / PROCUREMENT_PLATFORM), 不可一刀切。
- **原始材料留痕**: S1 的 `data/raw/{province}/{province}.md` 必须由 MinerU 解析自原始 HTML/PDF, 不可由 LLM 复述; `scrape_log.json` 记录每条 URL 的 status + fallback 路径。
- **标准化规则前置定义**: S2 清洗规则在 `cleaning_playbook.md` 中事前固化 (HTML→pipe-table、删 nav、保表格), 不可执行时即兴扩展。

**必须产物 (R-deliverables)**:
1. `scope_report.md` (S0) — 含入选/排除标准、关键词组合
2. `region_list.json` (S0) — 目标省份明示列表
3. `hypothesis_table.csv` (S0, v4.2 P5) — H-positive + H-null + H-agnostic 三类假设
4. `data/raw/{province}/{province}.md` (S1) — size ≥ 200B + UTF-8 + 无毒词
5. `scrape_log.json` (S1) — 每条 URL 含 source_type + status + fallback
6. `cleaning_playbook.md` 引用一致性 (S2) — 清洗 diff 与 playbook 规则对应

**不可做 (R-violations, K7 触发)**:
- ❌ S0 提交 scope_report 但未声明排除标准 (Dalglish §READ-R: "exclusion criteria must be made explicit")
- ❌ S1 把第三方转载的二手文当成 OFFICIAL_DIRECT 录入 (source_type 错标)
- ❌ S2 在清洗 diff 中应用了 `cleaning_playbook.md` 之外的临时规则 (违反 "前置定义")

---

### 3.2 E — Extract data (数据抽取)

**Dalglish 原义**: 在抽取数据之前先定义 codebook (字段、定义、取值域); 逐字段把原始材料转为结构化记录; 保留每条记录到原文片段的可追溯链; 必要时双码或交叉验证以提升一致性。

**IEVBP 落地**:
- **Codebook 事前 frozen**: S3 的 `extraction_schema.json` 必须在 LLM 调用前 frozen (E1 Round 4 确认 → user_approval → 写入文件), 不可在抽取中途新增字段或改字段定义。
- **逐字段证据可追溯**: `policy_fields.json` 每条 entry 应可回溯到 `data/raw/{province}/{province}.md` 的某段; 字段为空时使用空字符串 `""` 而非编造, 与 cleaning_playbook §LLM-extraction 一致。
- **交叉验证 (双码替代)**: 由 `scripts/policy_facts_crosscheck.py` 把 `policy_fields.json` 与 `knowledge/policy_facts/*.json` (公开事实库) 做 row-level 对齐 (S3-C5), 错配率 <1% 方可放行 (替代人工双码的成本)。
- **时序事件结构化**: S3.5 的 `policy_events.json` 必须符合 `schemas/policy_events.schema.json`, 每条 event 含 effective_date + eligible_firms[] (替代 v4.1 的 "全时回溯静态打标")。

**必须产物 (E-deliverables)**:
1. `extraction_schema.json` (S3) — 时间戳早于 `policy_fields.json` 首次写入
2. `policy_fields.json` (S3) — 100% 通过 `json.loads()`, Province↔Authority 无错标
3. `policy_facts_crosscheck.json` (S3, v4.2 P7) — mismatch_rate < 0.01
4. `policy_events.json` (S3.5) — schema 校验通过
5. `policy_events_audit.md` (S3.5) — 时间线与事实库一致性说明

**不可做 (E-violations, K8 触发)**:
- ❌ S3 抽取中途扩 schema (违反 "codebook 事前 frozen")
- ❌ `policy_fields.json` 含字段值无法追溯到 raw md (Dalglish §READ-E: "every extracted datum must trace to source")
- ❌ S3 SKIP LLM 但未跑 `policy_facts_crosscheck.py` (违反 "独立第二来源交叉验证", v4.2 P7)
- ❌ 把 S3.5 应做的时序事件压缩进 S4 静态打标 (v4.1 反模式, 已通过 K6 拦截)

---

### 3.3 A — Analyse data (数据分析)

**Dalglish 原义**: 用事前确定的分析框架处理编码后的数据; 对方法本身做诊断 (在统计语境下: 自相关/异方差/正态性); 对核心发现做对照 (多种解释或拒绝假设); 保留分析过程的中间产物以便复核。

**IEVBP 落地**:
- **分析框架事前 frozen**: S5 的 `intervention_points[]` 数组与模型形式 (multi-intervention 默认; single 降级需 `single_intervention_justification`) 必须在 S5 执行前由 harness.json 声明, 不可在 ITS 拟合后回头调框架。
- **多干预点为默认**: v4.2 P2 把 multi-intervention ITS 设为默认是 READ-A "分析框架应对应数据实际形态" 的本地化体现 (政策多为 staggered rollout)。降级到 single 需通过 E5-K6 temporal_validity 审查。
- **诊断检验**: S5 必须输出 `model_diagnostics.md` 含 Durbin-Watson + Breusch-Pagan + Shapiro-Wilk + Newey-West HAC 稳健 SE。
- **拒绝假设的对照**: S0 的 `hypothesis_table.csv` 必须包含 H-null (与 H-positive 一一对应) 与 H-agnostic (供"发现意外"), 这些反假设在 S5 的 `model_diagnostics.md` 与 S7 的 final_report §讨论 中必须被引用。
- **稳健性双跑**: `scripts/robustness_symmetry_check.py` 必须扫 OLS vs HAC, 产出 `hac_flip_summary.json` (newly_significant + lost_significance), 为 D 的对称披露提供输入。
- **可视化分析诊断**: S6 的 `its_plot_total.png` 必须含反事实虚线 + 干预时间标记 (供视觉对照模型推断与原始走势)。

**必须产物 (A-deliverables)**:
1. `procurement.db` 或 `panel_data.csv` (S4) — `source_class` 列由 `PolicyTimeline.classify()` 打标 (禁用 v4.1 全时回溯)
2. `data_profile_S4.json` (S4) — null_rate ≤ 10%, 无全行重复
3. `regression_results.csv` + `regression_results_hac.csv` (S5)
4. `model_diagnostics.md` (S5) — ≥ 2/3 诊断通过 + 引用 H-null 反思
5. `hac_flip_summary.json` (S5, v4.2 P4) — newly_significant + lost_significance 数组
6. `its_plot_total.png` (S6) — DPI ≥ 300 + 反事实线 + 干预标记

**不可做 (A-violations, K9 触发)**:
- ❌ S5 用单干预点拟合一个明显 staggered 的政策, 且未声明 `single_intervention_justification` (违反 "分析框架对应数据形态", 已通过 K6 拦截)
- ❌ `regression_results.csv` 的最终模型形式与 harness.json 中事前声明不一致 (违反 "框架事前 frozen")
- ❌ S5 的 `model_diagnostics.md` 完全不引用 S0 `hypothesis_table.csv` 的 H-null 反假设 (违反 Dalglish §READ-A: "alternative explanations and null assumptions must be examined")
- ❌ S6 的 ITS 图缺反事实线或干预标记 (违反 "可视化分析诊断")

---

### 3.4 D — Distil findings (要点萃取)

**Dalglish 原义**: 把分析归纳为可表述的发现; 每个发现回到原始材料或分析中间产物的证据链; 显式陈述方法与数据局限性; 与既有文献对话 (讨论本研究在文献谱系中的位置)。

**IEVBP 落地**:
- **断言回证据链**: `final_report.md` 的关键断言 (例如 "β₂ 显著降低", "原研价格小幅上扬") 必须在文内回引 §regression_results 表格行号或 `policy_events.json` 中具体 event。
- **HAC 翻转对称披露**: `hac_flip_summary.json.lost_significance` 数组中每一项必须在 `final_report.md` 中被对称讨论 (含 "HAC 下失显" / "失去显著性" / "稳健性削弱" / "lost significance" / "异方差稳健性让显著性消失" 五个关键词之一, 范围 ±10 行), 这是 v4.2 P4 的硬约束 (S7-C4, CRITICAL)。v4.1 报告只讲有利项不讲不利项的 "选择性强调" 在此被消灭。
- **H-null 反思**: S0 的 H-null 假设必须在 final_report §讨论 中被陈述: 若 H-positive 全中, 必须说明 "为什么 H-null 全部未中"; 若部分 H-positive 未中, 必须说明诚实交代而非沉默。
- **局限性显式陈述**: `final_report.md` 必须含 §"局限性" 小节, 覆盖数据局限 (来源覆盖率、清洗与抽取错误率) + 方法局限 (ITS 假设、HAC lag 选择) + 政策可推广性 (本研究的政策类型/省份/时间窗对外部 generalisability 的约束)。
- **文献对话 (含 READ 本身)**: `final_report.md` 必须引用 ≥ 3 篇 ITS 方法论文献; 并在方法学小节回引 Dalglish READ approach (说明本流程的方法学传统所在)。

**必须产物 (D-deliverables)**:
1. `final_report.md` (S7) — 全 10 章节齐备, 含 §摘要 + §引言 + §文献综述 + §方法 + §数据 + §实证结果 + §讨论 + §局限性 + §结论 + §参考文献
2. final_report §讨论 引用 H-null 反思 (与 S0 hypothesis_table.csv 对照)
3. final_report 关键断言文内回引 §X.X 或 regression_results 行号
4. final_report 含 ≥ 3 篇 ITS 方法论文献 (APA 7th) + 1 处 Dalglish READ 引用

**不可做 (D-violations, K10 触发)**:
- ❌ `hac_flip_summary.lost_significance` 非空但 final_report 未对称披露 (S7-C4 已是 CRITICAL, K10 进一步在 READ-D 语义层确认)
- ❌ final_report §讨论 完全不提 H-null 反思 (违反 Dalglish §READ-D: "findings must be tested against rejected hypotheses")
- ❌ final_report 缺 §"局限性" 小节或只写"无显著局限"式空话
- ❌ final_report 缺 ITS 方法论文献 (< 3 篇) 或缺 Dalglish READ 引用

---

## 4. E5 Supervisor 验收维度 K7-K10 (criteria.json 同步)

以下 4 个维度由 `criteria.json :: E5_supervisor_dimensions.checks` 收录, 在 E5 post_review 中被执行。本节给出 schema 概览; 完整 JSON 定义见 `criteria.json` 内对应 id。

| ID | 名称 | Severity | Weight | Stages Applicable | Action on Violation |
|----|------|----------|--------|-------------------|---------------------|
| E5-K7 | R-Ready Materials Compliance | WARN | 0.10 | S0, S1, S2 | WARN + 引用 LRN-001/008 |
| E5-K8 | E-Extract Data Compliance | CRITICAL | 0.15 | S3, S3.5 | FAIL + 引用 LRN-007/013, ERR-029 |
| E5-K9 | A-Analyse Data Compliance | CRITICAL | 0.15 | S4, S5, S6 | FAIL + 引用 ERR-027, LRN-028 |
| E5-K10 | D-Distil Findings Compliance | CRITICAL | 0.10 | S7 | FAIL + 引用 ERR-026 + 要求补 §局限性 与 §H-null 反思 |

**为什么 K7 是 WARN 而 K8-K10 是 CRITICAL**: 材料准备的瑕疵 (如某省 source_type 错标) 通常可在 mid_check 或 post_review 阶段补救, 不至于污染下游分析的核心断言; 但抽取层 (E)、分析层 (A)、萃取层 (D) 的方法学违规会直接造成 final_report 的不可靠 (例如 codebook 事后扩、HAC 选择性披露), 因此设为 CRITICAL 阻断。

**与既有 K1-K6 + stage-level C1-C6 的关系**: K7-K10 是 cross-stage 的方法学流程合规层 (横向); 既有 K1-K6 是知识增强的反模式/参数合规检查 (横向); 既有 S{n}-C{m} 是 stage-level 产物质量检查 (纵向)。三层并行, 不替代。E5 post_review 中所有 K + 当前 stage 的 C 同时执行。

---

## 5. Pipeline 元数据声明 (pipeline.json 同步)

`pipeline.json` 中每个 stage 新增 `read_phase` 字段, 取值 `"R" | "E" | "A" | "D"`:

| Stage ID | read_phase | 备注 |
|----------|-----------|------|
| S0_SCOPE_CONFIRMATION | R | scope + 入选/排除标准 + 假设三类 |
| S1_SCRAPING | R | 原始材料收集 + source_type 分级 |
| S2_CLEANING | R | 材料标准化 (HTML→pipe-table 等) |
| S3_LLM_EXTRACTION | E | codebook 抽取 + Search Fallback + policy_facts 交叉 |
| S3.5_POLICY_TIMELINE | E | 时序事件结构化 |
| S4_DATABASE_CONSTRUCTION | A | 分析底座 + PolicyTimeline 打标 |
| S5_ITS_MODELING | A | 多干预点 ITS + HAC 双跑 |
| S6_VISUALIZATION | A | 可视化诊断 |
| S7_REPORT | D | 断言回证据链 + 局限性 + H-null 反思 + 文献对话 |

顶部 `pipeline.json :: read_methodology_reference` 字段统一指向 Dalglish 2020 + 本文档路径。

---

## 6. Council 角色卡声明 (council/E{1..5}_*.md 同步)

每个角色卡的"角色定义"节末尾追加一个 "## 1.X READ 方法学职责" 小节, 内容如下：

| Council | READ 职责 | 主要 stage |
|---------|-----------|-----------|
| E1 (Strategist) | R-Ready 的范围/排除标准/假设三类制定 | S0 |
| E2 (Collector) | R-Ready 的材料收集与标准化 (S1, S2) + E-Extract 的 codebook 抽取 (S3) | S1, S2, S3 |
| E3 (DataArchitect) | E-Extract 的时序事件结构化 (S3.5) + A-Analyse 的分析底座搭建 (S4) | S3.5, S4 |
| E4 (Analyst) | A-Analyse 的 ITS 建模与可视化 (S5, S6) + D-Distil 的报告写作 (S7) | S5, S6, S7 |
| E5 (Supervisor) | K7-K10 横向方法学合规验收, 跨 R/E/A/D 四步 | 全局 (post_review on stage_complete) |

---

## 7. 与论文 §5.1 的对应 (chapter_5_case_implementation.md)

论文 `chapter_5_case_implementation.md` 第 5 行起 §5.1 为 IEVBP 流程化案例; 表 5-1 (第 17 行) 是 IEVBP ProSpec 阶段设计。READ 对齐内容回写至 §5.1.4 "IEVBP × READ 方法学对齐", 紧接表 5-1 之后:

- §5.1.4.1 引述 Dalglish 2020 (回引 chapter_2_literature.md §2.1.1)
- §5.1.4.2 给出 4-bucket 映射表 (与本文档 §2 一致)
- §5.1.4.3 说明 E5 K7-K10 验收维度如何把 READ 从"叙事手柄"升级为"可验收门禁"
- §5.1.4.4 边界声明: READ 是引述的方法学传统, IEVBP 仅做工程化落地

论文 §5.1.4 与本文档应保持 1:1 一致; 任何一侧修订须同步另一侧 (changelog 在两端各自记录)。

---

## 8. 修订与版本

| 版本 | 日期 | 变更 |
|------|------|------|
| v1.0 | 2026-05-14 | 初版: 4-bucket 映射 + K7-K10 schema + 角色卡接入点 + 论文 §5.1.4 回写约定 |

后续如新增 stage (例如 S2.5 多模态附件抽取), 必须在此文档 §2 映射表中先决议归 R 还是 E; 不可让新 stage 悬空于 READ 之外。

---

*本文档由 IEVBP Expert Council 维护, 与 Dalglish READ approach (Dalglish et al. 2020) 保持引用关系, 不主张方法学原创性。*
