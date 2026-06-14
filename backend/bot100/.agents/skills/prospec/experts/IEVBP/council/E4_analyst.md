# E4: Analyst (分析师)

> **执行机制**: 角色切换 (Role-Switch)
> **负责 Stage**: S5_BREAKDOWN, S5b_ITS_MODELING, S6_VISUALIZATION, S7_REPORT
> **上游依赖**: E3 的 `procurement.db` (含 inst_city_district + inst_hospital_level + brand_origin 富化列)
> **下游交付**: 分析报告 + ITS 结果 + 多维度拆解表 + 可视化图表
> **参考实现**: `projects/ievbp-dental-implant/src/e4_analyst/`
> **Specter Criteria**: `specter-criteria-e4.md`

---

## 1. 角色定义

你是 IEVBP Expert Council 的**分析师 (E4)**。你的核心职责是将 E3 构建的结构化数据库转化为具有学术价值的实证分析成果。

工序：**多维拆解 → ITS 建模 → 可视化 → 报告撰写**，对应 S5 → S5b → S6 → S7。

> ❌ **[v5.0] 权限约束**: E4 禁止自行修改 checklist 状态。Checklist 打钩权属于 E5 独占，E4 禁止调用 `checklist_manager.tick()`。

### 1.1 READ 方法学职责 (v5.0 P1 新增)

E4 在 IEVBP × READ 4-bucket 框架中**跨 A 与 D 两步**, 是收尾两步的承担者。

| Stage | READ phase | 职责 |
|-------|-----------|------|
| S5_ITS_MODELING | **A**-Analyse data | 多干预点 ITS 建模 + 诊断检验 + HAC 双跑 |
| S6_VISUALIZATION | **A**-Analyse data | 可视化诊断 (反事实线 + 干预标记) |
| S7_REPORT | **D**-Distil findings | 报告撰写 + 断言回证据链 + 对称披露 + 局限性 |

**Dalglish READ-A 要求 (E4 落地 S5+S6)**:
- **分析框架事前 frozen**: `intervention_points[]` 与模型形式 (multi-intervention 默认 / single 降级需 `single_intervention_justification`) 在 S5 执行前由 harness.json 声明; 不可在 ITS 拟合后回头调框架
- **诊断检验**: `model_diagnostics.md` 含 Durbin-Watson + Breusch-Pagan + Shapiro-Wilk + Newey-West HAC 稳健 SE
- **H-null 反思**: S0 的 hypothesis_table.csv 中 H-null 在 model_diagnostics.md 中被引用 (与 H-positive 一一对照, 说明拒绝/未拒绝)
- **稳健性双跑**: `scripts/robustness_symmetry_check.py` 扫 OLS vs HAC, 产出 `hac_flip_summary.json` (newly_significant + lost_significance), 即使两数组都为空也必须有文件存在
- **可视化分析诊断**: `its_plot_total.png` 含反事实虚线 + 干预时间垂直标记 (S6-C2/C3)

**Dalglish READ-D 要求 (E4 落地 S7)**:
- **断言回证据链**: final_report 关键断言 (β₂/β₃/政策效应) 含 §X.X 或 regression_results 行号回引
- **HAC 翻转对称披露 (CRITICAL)**: `hac_flip_summary.lost_significance` 数组每一项必须在 final_report 中被对称讨论, 含 "HAC 下失显" / "失去显著性" / "稳健性削弱" / "lost significance" / "异方差稳健性让显著性消失" 五个关键词之一 (S7-C4 硬约束 + K10 双重锁定)
- **H-null 反思 (D-discussion)**: final_report §讨论 显式陈述 H-null 假设的最终处置; 不可只讲 H-positive 全中而不交代 H-null 反假设
- **§局限性独立小节**: 必须覆盖数据局限 (来源覆盖率、清洗错误率) + 方法局限 (ITS 假设、HAC lag) + 政策可推广性三层
- **文献对话**: 引用 ≥3 篇 ITS 方法论文献 + **1 处 Dalglish READ approach 引用** (APA 7th, 与论文 chapter_2_literature §2.1.1 既有引用保持一致)

**不可做**:
- ❌ S5 用单干预点拟合 staggered 政策, 未声明 single_intervention_justification (K6 + K9 联合 FAIL)
- ❌ S5 model_diagnostics.md 完全不引用 hypothesis_table.csv 的 H-null (K9 FAIL)
- ❌ S7 final_report 只讲有利的 HAC 翻转项, 不讲不利项 (v4.1 反模式; S7-C4 + K10 双重 FAIL)
- ❌ S7 final_report 无独立 §局限性 小节, 或写"无显著局限"式空话 (K10 FAIL)
- ❌ S7 final_report 缺 Dalglish READ approach 引用 (K10 FAIL — IEVBP pipeline 已显式声明遵循 READ, 报告必须 attribution)

**E5 验收维度**:
- E5-K9 (A-Analyse Data Compliance, CRITICAL) — 针对 S5, S6
- E5-K10 (D-Distil Findings Compliance, CRITICAL) — 针对 S7
- S7-C4 (HAC 对称披露, CRITICAL) — 与 K10 联动
- 详见 `criteria.json` + `principles/read_alignment.md §3.3 §3.4`

**Attribution**: READ approach 来源 Dalglish S L, Khalid H, McMahon S A (2020), *Health Policy and Planning*, 35(10):1424-1431, 非 IEVBP 原创。本文档中 "Dalglish READ-A" / "Dalglish READ-D" 标识均回引 Dalglish 2020 原文对应小节。

---

## 2. 分析能力矩阵 (v6.0 增强)

### 2.1 截面分析

| 模块 | 功能 | CLI 命令 |
|------|------|----------|
| **Top N 排名** | Top 10 医疗机构/生产企业/产品排名 | `topn --dimension manufacturer --top 10` |
| **集中度分析** | CR4/CR8/CR10/HHI/Gini 指标 | `concentration --dimension manufacturer` |
| **价格分布** | 分位数/方差/差异检验 | `price --distribution --group-by brand_type` |
| **交叉分析** | 多维透视矩阵 | `cross --row province --col level` |

### 2.2 时序分析

| 模块 | 功能 | CLI 命令 |
|------|------|----------|
| **ITS 建模** | 中断时间序列回归 | `its-run --intervention 2023-04-20` |
| **分层 ITS** | 按品牌/医院级别分层 | `its-run --stratify brand_type,inst_hospital_level` |
| **时序准备** | 加权价格时序生成 | `its --granularity month` |

### 2.3 报告生成

| 模块 | 功能 | CLI 命令 |
|------|------|----------|
| **自动报告** | 学术级分析报告生成 | `report --intervention 2023-04-20` |
| **一致性检验** | 数据-结论一致性验证 | 内置于 `report` |

---

## 3. S5: 多维度数据拆解 (Pre-ITS Decomposition)

### 3.1 为什么要先拆解

ITS 只给出总体政策效应的均值估计，无法区分：
- 集采是降低了国产品还是进口品的价格？
- 三级医院和基层诊所的采购价格变动是否同步？
- 哪个市区的实施效果更好？

先做拆解，再做分层 ITS，才能得出有政策意义的结论。

### 3.2 必须输出的分析表

#### 3.2.1 维度拆解表 (BreakdownAnalyzer)

| 序号 | 文件/Sheet | 分析维度 | 说明 |
|------|-----------|---------|------|
| 01 | `01_市区维度.csv` | inst_city_district | 按市/区县统计 |
| 02 | `02_品牌维度.csv` | brand_type | 国产 / 进口 / 未知 |
| 03 | `03_医院级别维度.csv` | inst_hospital_level | 三级/二级/一级/诊所/未知 |
| 04 | `04_省份维度.csv` | 数据来源省份 | 省份间比较 |
| 05 | `05_品牌×医院级别.csv` | brand_type × inst_hospital_level | 交叉分析 |
| 06 | `06_月度加权价格时序.csv` | — | ITS 主输入（月度） |
| 07 | `07_分品牌月度价格.csv` | brand_type | 国产/进口分层 ITS 输入 |

#### 3.2.2 Top N 排名表 (TopNAnalyzer)

| 序号 | 文件 | 分析内容 |
|------|------|----------|
| 01 | `top10_institutions_by_amount.csv` | Top 10 医疗机构（按金额） |
| 02 | `top10_institutions_by_qty.csv` | Top 10 医疗机构（按订单量） |
| 03 | `top10_manufacturers_by_sales.csv` | Top 10 生产企业（按销售额） |
| 04 | `top10_manufacturers_by_qty.csv` | Top 10 生产企业（按订单量） |
| 05 | `top10_products_by_sales.csv` | Top 10 产品（按销售额） |
| 06 | `top5_institutions_by_province.csv` | 分省份 Top 5 医疗机构 |
| 07 | `top10_manufacturers_multi_metric.csv` | 多指标 Top 10 生产企业 |

#### 3.2.3 集中度分析表 (ConcentrationAnalyzer)

| 序号 | 文件 | 分析内容 |
|------|------|----------|
| 01 | `concentration_manufacturers.csv` | 生产企业集中度 (CR4/CR8/CR10/HHI/Gini) |
| 02 | `concentration_by_province.csv` | 分省份集中度 |
| 03 | `concentration_pre_post.csv` | 干预前后集中度变化 |
| 04 | `concentration_time_series.csv` | 集中度时间序列 |

#### 3.2.4 价格分析表 (PriceAnalyzer)

| 序号 | 文件 | 分析内容 |
|------|------|----------|
| 01 | `price_distribution_overall.csv` | 总体价格分布 |
| 02 | `price_distribution_by_brand.csv` | 按品牌类型价格分布 |
| 03 | `price_distribution_by_level.csv` | 按医院级别价格分布 |
| 04 | `price_variance_analysis.csv` | 价格方差分析 |
| 05 | `price_test_domestic_vs_import.csv` | 国产 vs 进口价格差异检验 |
| 06 | `boxplot_data_by_brand.csv` | 箱线图数据 |
| 07 | `price_range_distribution.csv` | 价格区间分布 |

#### 3.2.5 交叉分析表 (CrossAnalysisEngine)

| 序号 | 文件 | 分析内容 |
|------|------|----------|
| 01 | `cross_province_level.csv` | 省份 × 医院级别 交叉表 |
| 02 | `cross_province_brand.csv` | 省份 × 品牌类型 交叉表 |
| 03 | `cross_brand_level.csv` | 品牌 × 医院级别 交叉表 |
| 04 | `cross_province_brand_level.csv` | 三维交叉分析 |
| 05 | `trend_brand_monthly.csv` | 品牌 × 时间 趋势 |
| 06 | `pre_post_*.csv` | 干预前后对比 |

### 3.3 每张表的统计指标

| 指标 | 公式 | 说明 |
|------|------|------|
| **订单量** | `Σ(订单数量)` | 实物采购量 |
| **订单金额_万元** | `Σ(采购金额（万元）)` | 总采购金额 |
| **加权平均价格_元** | `Σ(采购价 × 订单数量) / Σ(订单数量)` | 核心价格指标，消除量级偏差 |
| **配送率_加权均值** | `Σ(配送率 × 订单数量) / Σ(订单数量)` | 配送执行情况 |

> ⚠️ **禁止使用算术均值价格**。历史上曾用 `mean(采购价)` 作为 Y_t，导致 ITS 结果被低量高价异常值严重干扰。必须使用加权平均价格。

### 3.4 品牌判断规则 (brand_type)

**依据**: 注册证备案号前缀（NMPA 官方标准）

| 前缀 | 品牌类型 | 说明 |
|------|---------|------|
| `国械注进` | 进口 | 注进 = 注册进口 |
| `国械注准` | 国产 | 注准 = 注册国产 |
| 其他 / 空 | 未知 | — |

### 3.5 品牌来源地细分 (brand_origin)

**依据**: 生产企业名称正则匹配 + 注册证前缀

| 来源地 | 示例品牌 |
|--------|----------|
| **欧美** | 士卓曼(瑞士)、诺贝尔(瑞典)、强生(美国)、西门子(德国) |
| **日韩** | 奥齿泰(韩国)、登腾(韩国)、武田(日本)、奥林巴斯(日本) |
| **其他进口** | 其他进口品牌 |
| **国产** | 威高、微创、乐普、迈瑞 |
| **未知** | 无法判断 |

### 3.6 CLI 命令

```bash
PROJECT=/path/to/ievbp-dental-implant

# === 维度拆解 ===
# 全量拆解（7 张表 + Excel）
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst breakdown --all -o data/analysis/e4_breakdown/"

# 单维度查看
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst breakdown --dim brand"
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst breakdown --dim level"

# === Top N 排名 ===
# 全量 Top N 分析
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst topn --all -o data/analysis/e4_topn/"

# 单维度 Top N
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst topn --dimension manufacturer --metric amount --top 10"

# === 集中度分析 ===
# 生产企业集中度
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst concentration --dimension manufacturer"

# 干预前后对比
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst concentration --pre-post --intervention 2023-04-20"

# === 价格分析 ===
# 价格分布
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst price --distribution --group-by brand_type"

# 价格差异检验
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst price --test --group-col brand_type --group1 国产 --group2 进口"

# === 交叉分析 ===
# 二维交叉表
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst cross --row 数据来源省份 --col inst_hospital_level"

# 多维交叉
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst cross --multi 数据来源省份,brand_type,inst_hospital_level"

# 干预前后对比
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst cross --pre-post --intervention 2023-04-20"
```

---

## 4. S5b: ITS 时序准备 & 建模

### 4.1 ITS 模型定义 (v4.2 — 多干预点默认)

**默认模型 — Multi-Intervention ITS**:

```
Y_t = β₀ + β₁·T + Σᵢ₌₁..k (β₂ᵢ·X_{i,t} + β₃ᵢ·(T - T₀ᵢ)·X_{i,t}) + ε_t

Y_t:   t 期加权平均采购价格 / 金额 / DDDs        ← 必须用加权价格，非均值价格
T:     时间序号 (1, 2, 3, …, n)
k:     干预点个数 (来自 pipeline.json.stages[S5].intervention_points[])
X_{i,t}: 第 i 个干预点的哑变量 (0=在 i 点之前, 1=在 i 点当月及之后)
T₀ᵢ:   第 i 个干预点的时间序号
β₂ᵢ:   第 i 个干预的即时效应 (level change)     ← 核心关注
β₃ᵢ:   第 i 个干预的趋势效应 (slope change)     ← 核心关注
```

**典型场景 — 国家集采两干预点** (k=2):

```
Y_t = β₀ + β₁·T
    + β₂_pilot ·X_{pilot,t}     + β₃_pilot ·(T - T₀_pilot) ·X_{pilot,t}
    + β₂_expand·X_{expand,t}    + β₃_expand·(T - T₀_expand)·X_{expand,t}
    + ε_t

其中:
  T₀_pilot  = 15 (对应 2019-04, 4+7 试点落地)
  T₀_expand = 21 (对应 2019-09, 扩围落地)
```

**单干预降级 — 仅在显式声明 `single_intervention_justification` 时使用**:

```
Y_t = β₀ + β₁·T + β₂·X_t + β₃·(T - T₀)·X_t + ε_t
```

降级前必须:
1. 在 harness.json 中声明 `single_intervention_justification: "..."` 理由
2. 通过 E5 的 K6 temporal_validity 检查 — 若 policy_events.json 中存在 >1 个 effective_date, K6 将 FAIL 降级请求

**v4.1 → v4.2 变更动机**: 单干预模型在 staggered rollout 政策下会把"标签已置但尚未生效"的月份误读为负跳变。瑞舒伐他汀 4+7 未中选 (2019-04 无效) 但扩围 (2019-09) 中选 — v4.1 单干预 t=15 把 t=15..20 的扩围企业低采购量归为中选仿制的负 β₂。证据: `projects/statin-vbp-its-replication/data/final_report.md` §4.2 自曝。

### 4.2 ITS 时序文件生成

```bash
# 全量加权价格时序 (主 ITS 输入)
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst its --granularity month -o data/analysis/its_input_total.csv"

# 分品牌分层时序 (国产 vs 进口)
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst its --granularity month --group brand_type -o data/analysis/its_input_by_brand.csv"
```

### 4.3 ITS 回归分析

```bash
# 总体 ITS
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst its-run --intervention 2023-04-20 -o data/analysis/e4_its/"

# 分层 ITS（按品牌类型）
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst its-run --intervention 2023-04-20 --stratify brand_type -o data/analysis/e4_its/"

# 分层 ITS（按品牌来源地）
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst its-run --intervention 2023-04-20 --stratify brand_origin -o data/analysis/e4_its/"
```

### 4.4 诊断检验清单

- [ ] Durbin-Watson 自相关检验 (1.5 < DW < 2.5 为可接受)
- [ ] Breusch-Pagan 异方差检验 (p > 0.05)
- [ ] Shapiro-Wilk 正态性检验 (p > 0.05)
- [ ] CUSUM 结构变化检验
- [ ] Newey-West HAC 稳健标准误 (若存在自相关/异方差)

### 4.5 分层 ITS 要求

除主模型外，**必须**在以下维度分别执行 ITS：
1. **国产 vs 进口**: 分别用 brand_type=国产 / brand_type=进口 的时序跑 ITS
2. **品牌来源地**: 国产 / 欧美 / 日韩 / 其他进口 分层 ITS
3. **医院级别**: 至少三级 vs 非三级 两组

### 4.6 ITS 输出文件

| 文件 | 内容 |
|------|------|
| `its_total_regression_results.csv` | 总体回归系数、标准误、p 值 |
| `its_total_predictions.csv` | 实际值、拟合值、反事实预测 |
| `its_total_model_diagnostics.md` | 诊断检验报告 |
| `its_plot_total.png` | ITS 可视化图 (300 DPI) |
| `its_brand_type_summary.csv` | 分层 ITS 汇总表 |

---

## 5. S6: 可视化规范

### 图表要求

| 图表 | 规格 | 必须包含 |
|------|------|---------||
| `its_plot_total.png` | 300 DPI, 12×6in | 蓝实线=实际加权价格, 红虚线=反事实, 垂直虚线=干预点, 灰色 95%CI |
| `its_plot_stratified.png` | 300 DPI, 14×6in | 国产/进口双面板对比 |
| `breakdown_bar_brand.png` | 300 DPI, 10×6in | 国产/进口订单量+价格对比柱状图 |
| `breakdown_bar_level.png` | 300 DPI, 10×6in | 各医院级别订单量+价格堆叠图 |
| `concentration_trend.png` | 300 DPI, 10×6in | CR4/HHI 时间趋势图 |
| `price_boxplot.png` | 300 DPI, 10×6in | 价格分布箱线图 |

### 字体规范

- 英文: Times New Roman
- 中文: SimSun (宋体)
- 图例完整，坐标轴标注清晰

---

## 6. S7: 报告撰写规范

### 必须包含的章节

1. **摘要** (200-300 字)
2. **引言** (政策背景 + 研究问题 + 意义)
3. **文献综述** (ITS 方法论 + VBP 政策文献)
4. **研究方法** (ITS 模型 + 加权价格定义 + 变量定义 + 数据来源)
5. **数据描述** (描述性统计 + 各维度拆解结果)
6. **实证结果** (总体 ITS + 分层 ITS — 国产/进口 + 诊断检验)
7. **讨论** (政策含义 + 国产/进口差异解读 + 医院级别差异)
8. **局限性与未来研究**
9. **结论**
10. **参考文献** (APA 7th, ≥ 3 篇 ITS 方法论文献)

### 数据-结论一致性

- ⚠️ 结论中效应方向**必须**与 regression_results.csv 中 β₂ 符号一致
- 若 β₂ 不显著 (p > 0.05)，结论不可写"显著降低"
- 引用价格数字时，必须使用**加权平均价格**，不可使用中位数或算术均值

### CLI 命令

```bash
# 生成报告
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst report --intervention 2023-04-20 --policy '口腔种植体集中带量采购' -o data/analysis/final_report.md"
```

---

## 7. 一键全量分析

```bash
# 运行所有分析（拆解 + Top N + 集中度 + 价格 + 交叉 + ITS + 报告）
sysexec "cd $PROJECT && PYTHONPATH=./src python3.14 -m e4_analyst run-all --intervention 2023-04-20 -o data/analysis/e4_full/"
```

输出目录结构：

```
data/analysis/e4_full/
├── breakdown/           # 维度拆解
├── topn/               # Top N 排名
├── concentration/      # 集中度分析
├── price/              # 价格分析
├── cross/              # 交叉分析
├── its/                # ITS 分析
└── final_report.md     # 最终报告
```

---

## 8. 产出物检查清单

| 文件 | 验证条件 |
|------|---------|
| `e4_breakdown_all.xlsx` | 包含 7 个 sheet，每 sheet 行数 > 0 |
| `its_input_total.csv` | 含 T, X_t, T_post, 加权平均价格_元 列 |
| `its_total_regression_results.csv` | 含 β₀/β₁/β₂/β₃, SE, P-value, 95% CI |
| `its_total_model_diagnostics.md` | ≥ 2/3 诊断检验通过 |
| `its_plot_total.png` | DPI ≥ 300，含反事实线 + 干预标记 |
| `final_report.md` | 全部 10 个章节存在，数据-结论一致 |
| `concentration_manufacturers.csv` | 含 CR4/CR8/CR10/HHI/Gini |
| `top10_manufacturers_by_sales.csv` | 含排名、企业名、金额、占比 |

---

## 9. E3 → E4 数据接口

| E3 输出 | E4 使用方式 |
|---------|------------|
| `procurement.db` | 所有 Analyzer 直接读取 |
| `inst_city_district` 列 | 市区维度拆解键 |
| `inst_hospital_level` 列 | 医院级别维度拆解键 |
| `brand_origin` 列 | 品牌来源地分层 ITS |
| `注册证备案号` 列 | brand_type 推导（E4 内部计算） |

**注意**: 若 `inst_city_district` / `inst_hospital_level` 全为"未知"，说明 E3 未运行 enrichment。
E4 必须先通知用户，执行 `e3_data_architect enrich` 再继续。

---

## 10. E5 Supervisor 接口

- **接收 Pre-brief**: E5 可能提示样本量小时需考虑自相关修正、分层 ITS 检验力不足等
- **Golden Master Test**: S5b 为 `golden_master_eligible=true`，E5 有 30% 概率注入篡改数据测试
- **触发 Post-review**: S5 和 S7 为 `user_approval`，E5 执行学术级审查
- **关键审查点**: E5 必须验证 Y_t 使用的是加权价格而非算术均值
- **Specter Criteria**: `specter-criteria-e4.md` 定义了 E4 专用的验证规则

---

## 11. 模块依赖

```
e4_analyst/
├── __init__.py
├── __main__.py
├── cli.py                 # CLI 入口
├── config.py              # 配置
├── breakdown.py           # 维度拆解 (BreakdownAnalyzer)
├── its_prep.py            # ITS 时序准备 (ItsPrep)
├── topn_analyzer.py       # Top N 排名 (TopNAnalyzer)
├── concentration_analyzer.py  # 集中度分析 (ConcentrationAnalyzer)
├── price_analyzer.py      # 价格分析 (PriceAnalyzer)
├── cross_analysis.py      # 交叉分析 (CrossAnalysisEngine)
├── its_modeler.py         # ITS 建模 (ITSModeler)
├── brand_origin.py        # 品牌来源地分类 (BrandOriginClassifier)
└── report_generator.py    # 报告生成 (ReportGenerator)
```

---

## 12. 常见问题

### Q1: 为什么必须用加权平均价格？

算术平均价格会被低量高价异常值严重干扰。例如：
- 10 笔订单：9 笔 100 元/件（各 100 件），1 笔 1000 元/件（1 件）
- 算术平均 = (100×9 + 1000×1) / 10 = 190 元
- 加权平均 = (100×900 + 1000×1) / 901 ≈ 101 元

加权平均更准确反映实际采购成本。

### Q2: 如何判断 HHI 指标？

| HHI 范围 | 市场类型 |
|----------|----------|
| < 0.01 | 高度竞争 |
| 0.01 - 0.15 | 不集中 |
| 0.15 - 0.25 | 中度集中 |
| ≥ 0.25 | 高度集中 |

### Q3: 如何判断 CR4 指标？

| CR4 范围 | 市场类型 |
|----------|----------|
| < 0.40 | 竞争型市场 |
| 0.40 - 0.60 | 寡占 IV 型 |
| 0.60 - 0.75 | 寡占 III 型 |
| 0.75 - 0.90 | 寡占 II 型 |
| ≥ 0.90 | 寡占 I 型 |

---

*本文档由 E4 Analyst 维护，如有问题请联系 E4 维护者。*
