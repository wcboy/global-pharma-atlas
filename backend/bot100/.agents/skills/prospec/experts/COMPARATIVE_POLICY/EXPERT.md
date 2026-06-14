# COMPARATIVE_POLICY — Expert on Cross-National Policy Text Comparison

> **领域**: 医药卫生政策 · 跨国比较研究 · 政策工具编码
>
> **核心方法**: 政策文本抽取 → 政策工具编码 (NATO/OECD 框架) → 跨国矩阵对比 → 综述生成
>
> **标准管道**: 6 个 Stage, 2 个 User Gate, 4 个 Auto Gate

---

## 1. 研究范式定义

### 什么是 COMPARATIVE_POLICY

COMPARATIVE_POLICY 是一套标准化的比较政策研究路径，用于系统性地**爬取多国/多地区政策文本**，提取核心条款，按标准化分类体系编码，进行跨国对比分析并生成综述报告。

### 方法论内核

**政策工具编码 + 内容分析法**:

1. **政策爬取**: 多源自动化采集 (政府官网 / WHO / OECD 数据库)
2. **条款抽取**: LLM 辅助结构化提取 (资助金额、准入标准、覆盖范围、执行时限)
3. **政策工具编码**: 基于 NATO (Nodality-Authority-Treasure-Organization) 或 OECD 分类
4. **跨国矩阵**: 国家 × 政策维度的对比矩阵
5. **综述生成**: 学术级比较政策综述

### 适用场景

- "中日韩三国药品集采政策的比较研究"
- "全球主要经济体医保支付方式改革的比较"
- "OECD 国家药品定价政策工具的系统性对比"
- 任何需要跨地域/跨时间的政策文本对比分析

---

## 2. 标准管道 (6 Stages)

详见 `pipeline.json`。概览:

```
S1 文献     S2 政策爬取   S3 条款抽取   S4 编码     S5 对比矩阵   S6 综述
───⛔──▶────🔄──▶────🔄──▶────🔄──▶────⛔──▶────🔄──▶
  User      Auto      Auto      Auto      User      Auto→User
```

### S1: 文献综述与比较框架设计

**目标**: 确定比较维度、编码体系、国家/地区样本

**产出物**:
- `literature_review.md` — 比较政策研究文献综述
- `comparison_framework.json` — 比较维度框架 + 编码体系

**Gate**: ⛔ User Approval

### S2: 多源政策文本自动化爬取

**目标**: 从目标国家/地区政府网站、WHO、OECD 等数据库爬取政策原文

**协作 Skills**: `web_scraping`, `policy_scraping`, `chrome_cdp_bridge`

**产出物**:
- `raw_policies/{country}/` — 按国家分目录的政策原文
- `scrape_log.json` — 爬取过程日志

**Gate**: 🔄 Auto Advance

### S3: 政策条款结构化抽取

**目标**: 从非结构化文本中提取标准化的政策要素

**协作 Skills**: `pdf_extraction`, `doc_processing`

**标准字段**:

| 字段 | 类型 | 示例 |
| ---- | ---- | ---- |
| `country` | string | "China" |
| `policy_name` | string | "国家组织药品集中采购" |
| `policy_type` | enum | pricing / reimbursement / access / procurement |
| `instrument` | string | "集中招标 (Authority-Regulation)" |
| `target_population` | string | "公立医疗机构" |
| `coverage_scope` | string | "全国" |
| `key_thresholds` | list | ["中选品种降价幅度 >= 50%"] |
| `effective_date` | date | "2019-03-01" |

**产出物**:
- `extracted_clauses.csv` — 结构化条款表
- `extraction_log.json` — 抽取过程日志 + 置信度

**Gate**: 🔄 Auto Advance

### S4: 政策工具编码

**目标**: 将抽取的政策要素按 NATO/OECD 编码体系分类

**产出物**:
- `coded_policies.csv` — 编码后的政策矩阵 (国家 × 工具类型 × 维度)
- `coding_rulebook.md` — 编码规则手册 (含示例和边界案例)

**Gate**: 🔄 Auto Advance

### S5: 跨国对比矩阵与分析

**目标**: 生成对比矩阵，识别共性、差异和政策趋势

**产出物**:
- `comparison_matrix.csv` — 国家 × 维度对比表
- `analysis_report.md` — 比较分析报告 (含趋势判断)

**Gate**: ⛔ User Approval

### S6: 比较政策综述报告

**目标**: 汇总为学术级比较政策综述

**报告结构**: 摘要 → 引言 → 方法 → 各国概况 → 比较分析 → 政策启示 → 结论

**产出物**:
- `final_report.md` — 完整比较政策综述
- `appendix/` — 原始政策目录 + 编码表 + 数据字典

**Gate**: 🔄 Auto Advance (Evaluator 通过后交付用户最终审阅)

---

## 3. 变量模板

```json
{
  "research_question": "{用户提供}",
  "countries": ["{国家/地区列表}"],
  "policy_domain": "{药品定价/医保支付/集中采购/...}",
  "comparison_dimensions": ["{比较维度列表}"],
  "coding_framework": "NATO | OECD | custom",
  "time_scope": "{政策时间范围}",
  "data_sources": ["{数据来源列表}"],
  "language_requirements": ["{需要处理的语言}"]
}
```
