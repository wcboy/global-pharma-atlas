# HE_EVAL — Expert on Health Economic Evaluation

> **领域**: 卫生经济学评价 · 成本效果分析 · 预算影响分析
>
> **核心方法**: 决策树/Markov 模型 + BIA (Budget Impact Analysis) + 长期情景模拟
>
> **标准管道**: 7 个 Stage, 3 个 User Gate, 4 个 Auto Gate

---

## 1. 研究范式定义

### 什么是 HE_EVAL

HE_EVAL (Health Economic Evaluation) 是一套标准化的卫生经济学评价路径，用于评估医药政策/干预措施的**经济性** — 包括成本效果分析 (CEA)、成本效用分析 (CUA)、预算影响分析 (BIA) 和长期情景模拟。

### 方法论内核

**决策分析建模 + 预算影响分析**:

```
CEA/CUA: 决策树或 Markov 模型
  → ICER = ΔCost / ΔQALY (或 ΔDALY)
  → 与 WTP 阈值比较 (中国: 1-3 倍人均 GDP)

BIA: 流行病学方法
  → 目标人群 × 市场份额 × 单位成本
  → 新政策 vs 现状的预算差异 (3-5 年)

敏感性分析:
  → 单因素/多因素/概率敏感性分析 (PSA)
  → 龙卷风图 + 散点图 + 可接受性曲线 (CEAC)
```

### 适用场景

- "集采中选仿制药替代原研药的成本效果分析"
- "某创新药纳入医保目录的预算影响评估"
- "带量采购政策对医保基金的长期影响模拟"
- 任何需要经济性证据支撑政策决策的研究

---

## 2. 标准管道 (7 Stages)

```
S1 文献     S2 模型构建   S3 参数整理   S4 BIA     S5 敏感性    S6 情景模拟   S7 报告
───⛔──▶────⛔──▶────🔄──▶────🔄──▶────🔄──▶────⛔──▶────🔄──▶
  User      User      Auto      Auto      Auto      User      Auto→User
```

### S1: 文献综述与研究设计

**目标**: 检索卫生经济学评价文献，确定评价框架、模型类型、比较方案

**产出物**:
- `literature_review.md` — CEA/CUA/BIA 文献综述
- `study_design.json` — 研究设计 (模型类型 / 比较方案 / 时间范围 / 视角)

**Gate**: ⛔ User Approval

### S2: 决策模型构建

**目标**: 构建决策树或 Markov 模型，定义健康状态、转移概率、周期

**产出物**:
- `model_structure.md` — 模型结构说明 (含状态转移图)
- `model_code.py` — 可执行的模型代码 (Python)
- `state_transitions.json` — 状态转移概率矩阵

**Gate**: ⛔ User Approval — 模型结构需用户确认

### S3: 参数整理与数据准备

**目标**: 从文献/数据库整理所有模型参数 (成本、效用、转移概率、折现率)

**协作 Skills**: `web_scraping`, `pdf_extraction`, `doc_processing`

**标准参数表**:

| 参数类型 | 示例字段 | 来源 |
| -------- | -------- | ---- |
| 成本参数 | 药品单价、住院日均费、门诊次均费 | 集采结果 / 医保目录 |
| 效用参数 | QALY 权重 (EQ-5D) | 文献 / 效用值库 |
| 转移概率 | 疾病进展率、死亡率 | 流行病学数据 |
| 折现率 | 成本 5%、效果 5% (中国指南) | CHEERS 指南 |

**产出物**:
- `parameter_table.csv` — 完整参数表 (值/分布/来源/置信区间)
- `data_sources.md` — 数据来源说明

**Gate**: 🔄 Auto Advance

### S4: 预算影响分析 (BIA)

**目标**: 测算政策变化对医保基金的预算影响 (3-5 年)

**BIA 模型**:
```
年度预算影响 = Σ(目标人群_i × 市场份额_i × 单位成本_i) - 现状基线
```

**产出物**:
- `bia_results.csv` — 年度预算影响测算表
- `bia_report.md` — BIA 分析报告

**Gate**: 🔄 Auto Advance

### S5: 敏感性分析

**目标**: 单因素、多因素、概率敏感性分析 (PSA)

**产出物**:
- `sensitivity_results.csv` — 敏感性分析结果
- `tornado_plot.png` — 龙卷风图 (单因素)
- `scatter_plot.png` — CE 平面散点图 (PSA)
- `ceac.png` — 成本效果可接受性曲线

**Gate**: 🔄 Auto Advance

### S6: 长期情景模拟

**目标**: 多情景对比 (乐观/基准/悲观 + 政策变体)

**产出物**:
- `scenario_results.csv` — 多情景模拟结果
- `scenario_comparison.png` — 情景对比图
- `scenario_report.md` — 情景分析报告

**Gate**: ⛔ User Approval

### S7: 卫生经济学评价报告

**目标**: 按 CHEERS 2022 清单汇总为完整报告

**产出物**:
- `final_report.md` — 完整卫生经济学评价报告
- `cheers_checklist.md` — CHEERS 2022 合规清单
- `appendix/` — 附录 (参数表 / 代码 / 敏感性详表)

**Gate**: 🔄 Auto Advance → User 最终审阅

---

## 3. 变量模板

```json
{
  "research_question": "{用户提供}",
  "intervention": "{新政策/新药/新方案}",
  "comparator": "{现状/原方案}",
  "model_type": "decision_tree | markov | partitioned_survival",
  "perspective": "healthcare_system | societal",
  "time_horizon": "{如: 10 年}",
  "cycle_length": "{如: 1 年}",
  "discount_rate": {"cost": 0.05, "effect": 0.05},
  "outcome_measure": "QALY | DALY | LYG",
  "wtp_threshold": "{如: 1-3 倍人均 GDP}",
  "target_population": "{目标人群}",
  "data_sources": ["{数据来源列表}"]
}
```
