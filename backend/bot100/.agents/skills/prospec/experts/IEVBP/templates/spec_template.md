# 研究规格书 (IEVBP v4.2): {project_title}

> Expert: IEVBP | 方法: Interrupted Time Series | 创建: {date}
> Template version: IEVBP v4.2 (overrides protocol/templates/spec.md for VBP research)

---

## 1. 研究背景

{研究问题的背景、政策语境、为什么需要做这个研究}

## 2. 研究问题

**核心问题**: {Planner 从用户输入扩展的完整研究问题}

## 3. 研究假设 (v4.2: H-positive / H-null / H-agnostic 三层结构)

### 3.1 H-positive (预设方向)

| ID | 假设 | 方向 | 目标系数 | 文献依据 |
| -- | ---- | ---- | -------- | -------- |
| H1 | {假设 1} | {正/负} | β₂ of {series} < 0 | {Author, Year} |
| H2 | {假设 2} | {正/负} | β₃ of {series} < 0 | {Author, Year} |
| ... | | | | |

### 3.2 H-null (每条 H-positive 必须对应一条)

| ID | Null 假设 | 目标系数 | 对应 H-positive |
| -- | --------- | -------- | --------------- |
| H0_1 | β₂ of {series} = 0 (政策无即时效应) | β₂ of {series} | H1 |
| H0_2 | β₃ of {series} = 0 (政策无趋势效应) | β₃ of {series} | H2 |
| ... | | | |

### 3.3 H-agnostic (至少 1 条, v4.2 P5 必填)

> 预期方向未设定, 目的是让管线有机会"发现意外"。v4.1 的典型盲区是所有 H 都有预设方向, H1-H6 六条全中却掩盖了 8/32 符号翻转的问题。

| ID | 假设 | 关注系数 | 发现处理 |
| -- | ---- | -------- | -------- |
| Hagn_1 | {"未中选评价仿制"类 DDDs β₂ 的方向不预设, 若为正需讨论"原研流失承接 OR 打标错误"} | β₂ | 若为正 → final_report §4 必须给机制解释 |
| ... | | | |

### 3.4 H-positive / H-null 计数约束

`S0-C5` 硬约束: `count(H_positive) == count(H_null)` AND `count(H_agnostic) >= 1`

## 4. 变量定义

### 4.1 因变量 (Outcome)
- **名称**: {如: 药品月均加权价格}
- **计量**: {元/DDD, 元/片, 万元, 万 DDDs, ...}
- **聚合方式**: **必须加权平均** (E4_analyst.md §3.3), 不得用算术均值
- **来源**: {数据源}

### 4.2 自变量 — 干预点 (v4.2: 多干预点默认)

```
intervention_points: ["YYYY-MM", "YYYY-MM", ...]
```

| i | 干预点名称 | effective_date (YYYY-MM) | policy_id | 参考 policy_facts 文件 |
| - | ---------- | ------------------------ | --------- | ---------------------- |
| 1 | {4+7 试点} | 2019-04 | NVBP_4plus7 | knowledge/policy_facts/NVBP_4plus7.json |
| 2 | {扩围}     | 2019-09 | NVBP_expansion_1 | knowledge/policy_facts/NVBP_expansion.json |

若仅使用单干预点, 必须声明 `single_intervention_justification`:

```json
{
  "single_intervention_justification": "说明为何合理 (e.g., 数据颗粒度只能到季度; 所有企业在同月生效; ...)"
}
```

E5 的 K6 temporal_validity 会自动检查 (详见 `knowledge/policy_patterns.md`)。

### 4.3 政策状态分类 (v4.2 使用 PolicyTimeline)

- 不得使用 v4.1 的 `CASE WHEN 扩围中选='中选'` 全时回溯
- 必须调用 `scripts/policy_timeline.py` 的 `PolicyTimeline.classify(firm, year_month, generic_name, enterprise_nature)` 按月动态打标
- S3.5 阶段产出 `data/policy_events.json`; S4 在建库时引用

### 4.4 控制变量
- {变量 1}: {定义 + 来源}
- {变量 2}: {定义 + 来源}

## 5. 数据范围

| 维度 | 定义 |
| ---- | ---- |
| 时间 | {干预前 X 个月 + 干预后 Y 个月}, 窗口必须覆盖所有 intervention_points 前后各 ≥6 月 |
| 地域 | {全国 / 省级 / 城市; 若限定城市, scope_report 必须说明排除理由} |
| 药品 | {ATC 分类 / 具体品种} |
| 数据源 | {来源列表} |

## 6. 分析方法 (v4.2: 多干预点 ITS)

**默认模型**:

```
Y_t = β₀ + β₁·T + Σᵢ₌₁..k (β₂ᵢ·X_{i,t} + β₃ᵢ·(T - T₀ᵢ)·X_{i,t}) + ε_t
```

**诊断**: DW ∈ [1.3, 2.7], BG(lag=1) p>0.05, White p>0.05, F p<0.01, adj R² > 0.3

**稳健性**:
- 必做: Newey-West HAC (lag=2) 稳健 SE
- 必做: `scripts/robustness_symmetry_check.py` 产出 `hac_flip_summary.json`
- 必做: final_report §4 对称披露 lost_significance 清单 (S7-C4 硬约束)

**Golden Master 三重锚点** (v4.2 P6):
1. `paper_values`: {论文 β 参考值, 若可读取}
2. `arithmetic_identities`: 线性性 (Σ β₂ 子类 ≈ β₂ 合并)、定价 (ddds × price ≈ amount)
3. `domain_facts`: 引用 `knowledge/policy_facts/*.json`

## 7. 预期产出

| 产出 | 格式 | 说明 |
| ---- | ---- | ---- |
| 假设表 | CSV | hypothesis_table.csv (H-positive + H-null + H-agnostic) |
| 政策事件时间线 | JSON | policy_events.json (S3.5 产出) |
| 面板数据 | CSV | source_class 由 PolicyTimeline 动态打标 |
| 回归表 (OLS + HAC) | CSV | regression_results.csv + regression_results_hac.csv |
| 稳健性翻转摘要 | JSON | hac_flip_summary.json |
| 政策事实交叉报告 | JSON | policy_facts_crosscheck.json |
| ITS 趋势图 | PNG (300DPI) | 含反事实虚线 + 每个干预点的竖线 |
| 完整报告 | Markdown | 含 §4 对称披露 HAC 翻转清单 |

## 8. Scope 边界

### In Scope
- {明确包含}

### Out of Scope
- {明确排除}

## 9. 时间预算

| Stage | 预估耗时 |
| ----- | -------- |
| S0 范围确认 | {X 小时} |
| S1-S3 文献综述 + 数据采集 | {X 小时} |
| S3.5 政策时间线 | {X 小时} — 新增, 通常 <1h |
| S4 建库 | {X 小时} |
| S5-S6 建模+可视化 | {X 小时} |
| S7 报告 | {X 小时} |

## 10. v4.2 验收清单

- [ ] hypothesis_table.csv 包含 H-positive / H-null 各 N 条 + H-agnostic ≥1 条 (S0-C5)
- [ ] policy_events.json 存在且通过 schemas/policy_events.schema.json 校验 (S3.5)
- [ ] S3 执行 policy_facts_crosscheck.py 错配率 <1% (S3-C5)
- [ ] source_class 由 PolicyTimeline.classify() 动态打标, 无全时回溯 (S4)
- [ ] intervention_points[] 覆盖 policy_events.json 所有 effective_date, 或声明 single_intervention_justification (S5, K6)
- [ ] HAC 稳健性 lost_significance 条目在 final_report 中对称披露 (S7-C4)
- [ ] golden_master 三层锚点均打分 (S5-C6)
