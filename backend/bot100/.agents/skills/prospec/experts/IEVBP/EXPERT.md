# IEVBP — Expert Council on VBP Policy Implementation Effects

> **领域**: 医药卫生政策 · 带量采购 · 准实验设计
>
> **核心方法**: 间断时间序列 (ITS) — 多干预点分段线性回归 (v4.2 默认)
>
> **架构**: Expert Council v1.0 — 5 子专家混合执行 (3 角色切换 + 2 真裂变)
>
> **标准管道**: 9 个 Stage (含 S3.5 政策时间线), 4 个 User Gate, 5 个 Auto Gate

---

## _v4_2_changelog

**IEVBP v4.1 → v4.2** (发布日: 2026-04-22)

证据锚点: `projects/statin-vbp-its-replication/data/appendix/golden_master_comparison.md`

### 🔴 核心修复 (数值硬伤)
- **P1** — 新增 `S3.5_POLICY_TIMELINE` 阶段 + `scripts/policy_timeline.py`; `source_class` 改为 `(企业, 月份) → class` 时序状态机, 替代 v4.1 静态全时回溯打标。直接修复瑞舒中选仿制 DDDs β₂ 从论文 +347.87 → v4.1 -145.29 的符号翻转。
- **P2** — `pipeline.json S5.intervention_points[]` 数组成为默认, `model_formula_multi` 为多干预版本; 单干预降级需声明 `single_intervention_justification`。
- **P3** — E5 新增 `K6 temporal_validity` 维度 (`scripts/e5_checks/check_k6_temporal_validity.py`) + `knowledge/policy_patterns.md` (PTRN-001..004)。E5 不再只验证集合完整性, 而是主动审查时序语义。

### 🟡 方法学严谨度
- **P4** — `scripts/robustness_symmetry_check.py` + S7 `hac_disclosure_gate`: HAC 稳健性翻转必须对称披露, `lost_significance` 非空而 `final_report` 未讨论则 FAIL。
- **P5** — `templates/spec_template.md §3` 强制 H-positive / H-null / H-agnostic 三层假设结构 + S0-C5 硬约束。
- **P6** — `criteria.json S5-C6` Golden Master 升级为三层锚点: `tier_1_paper_values` (0.4) + `tier_2_arithmetic_identities` (0.3) + `tier_3_domain_facts` (0.3)。论文被封印时 tier_2+3 保底。
- **P7** — `knowledge/policy_facts/NVBP_4plus7.json` + `NVBP_expansion.json` + `scripts/policy_facts_crosscheck.py`: S3 即使 SKIP LLM 也强制跑 row-level 对齐, 错配率 >1% 触发 mid_check escalation。

### 机制升级
- 知识库扩增 LRN-028 ~ LRN-034 (7 条), ERR-023 ~ ERR-029 (7 条防御规则)
- `schemas/policy_events.schema.json` 新增
- E5 脚本矩阵 10 → 11 (增 K6), doctest 总数从 341 → 379+ (新增 policy_timeline 42 + K6 38 + crosscheck 31 + symmetry 27)

### 向下兼容
- `pipeline.json.pipeline_version` 字段做版本分流, 旧 harness (无此字段) 默认 4.2 行为; 显式 `pipeline_version="4.1"` 保留 v4.1 语义
- v4.1 的 5 子专家 hybrid 架构、Circuit Breaker、Dehydration、10 个 E5 K/M 脚本全部保留

---

## 1. Expert Council 架构

### 1.1 从单体 Expert 到 Expert Council

> **v4.0 架构升级**: IEVBP 从单体 Generator 升级为 **Expert Council (专家委员会)**。5 个子专家各有明确职责边界，通过混合执行机制 (角色切换 + 真裂变) 协作完成 8-Stage 管道。

### 1.2 Council 成员

```
                     ┌──────────────────────────┐
                     │    E5: Supervisor         │ ← 真裂变 (subagent)
                     │    知识注入 + 质量监督     │   加载 knowledge/ 全量
                     │    经验教练 + 反模式检测   │
                     └────────────┬─────────────┘
                                  │ pre-brief / mid-check / post-review
           ┌──────────────────────┼──────────────────────┐
           │                      │                      │
     ┌─────▼──────┐        ┌─────▼──────┐        ┌─────▼──────┐
     │ E1: Strat.  │       │ E2: Collect.│       │ E3: DataA. │
     │ 角色切换     │──────▶│ 真裂变      │       │ 角色切换    │
     │ S0          │ spec  │ S1+S2+S3   │       │ S4         │
     └─────────────┘       └──────┬─────┘       └──────┬─────┘
                                  │                     │
                            ┌─────┴──────┐              │
                            │ Province    │              │
                            │ Workers     │              │
                            │ (asyncio)   │              │
                            └────────────┘              │
                                                        │
                                ┌───────────────────────┘
                                │
                          ┌─────▼──────┐
                          │ E4: Analyst │
                          │ 角色切换     │
                          │ S5+S6+S7   │
                          └────────────┘
```

| 编号 | 角色 | 执行机制 | 负责 Stage | 详细定义 |
|------|------|----------|-----------|---------|
| E1 | **Strategist** (策略师) | 角色切换 | S0 | `council/E1_strategist.md` |
| E2 | **Collector** (采集器) | 真裂变 | S1+S2+S3 | `council/E2_collector.md` |
| E3 | **DataArchitect** (数据架构师) | 角色切换 | S4 | `council/E3_data_architect.md` |
| E4 | **Analyst** (分析师) | 角色切换 | S5+S6+S7 | `council/E4_analyst.md` |
| E5 | **Supervisor** (监管者) | 真裂变 | 全局 | `council/E5_supervisor.md` |

### 1.3 执行机制说明

**角色切换 (Role-Switch)**: 同一个 Agent session 内，根据当前 Stage 加载对应子专家的定义文件作为行为约束。优点：零冷启动开销 + 保持上下文连续性。适用于强交互型角色 (E1/E3/E4)。

**真裂变 (True Fission)**: 通过 `sessions_spawn` 裂变为独立的 subagent，拥有隔离的上下文。优点：保持客观性（E5）、支持并行（E2）。

### 1.4 E5 Supervisor 的三种介入模式 (Hybrid 协议)

| 介入时机 | 模式 | 生效方式 | 说明 |
|----------|------|---------|------|
| **Pre-brief** | Advisory (建议型) | 生成 `advisory_{stage_id}.md`，不阻塞 | 工作前注入历史经验警告 |
| **Mid-check** | Advisory → Blocking | 每 Batch 结束后抽检；严重问题升级为 Blocking | E2 省份批次间抽检 |
| **Post-review** | Blocking (阻断型) | Stage 完成后执行完整评审；FAIL 必须修复 | 继承 ProSpec Evaluator |

---

## 2. 研究范式定义

### 什么是 IEVBP

IEVBP (Implementation Effects of Volume-Based Procurement) 是一套标准化的实证研究路径，用于评估**带量采购 (VBP) 政策**对药品/耗材价格、采购量、市场结构等维度的实施效应。

### 方法论内核

**间断时间序列 (ITS)** — 最强的准实验设计之一，适用于政策干预的自然实验评估：

```
Y_t = β₀ + β₁·T + β₂·X_t + β₃·(T - T₀)·X_t + ε_t

β₀: 干预前截距 (baseline level)
β₁: 干预前趋势 (pre-intervention slope)
β₂: 干预即时效应 (level change at intervention)
β₃: 干预趋势效应 (slope change post-intervention)
T:  时间变量 (月/季度序号)
X_t: 干预哑变量 (0=干预前, 1=干预后)
T₀: 干预时间点
```

### 适用场景

- "口腔种植体集采对种植牙全流程费用的影响"
- "第 X 批国家集采对中选药品价格的影响"
- "某省集采政策对仿制药替代率的效应"
- 任何 VBP 相关的 before-after 准实验评估

---

## 3. 五阶段工作流

```
Phase 0: 需求对话        Phase 1: 政策研判        Phase 2: 政策收集+提取       Phase 3: 数据库构建      Phase 4: 分析+报告
┌───────────────┐     ┌───────────┐     ┌───────────────────────┐     ┌─────────────┐     ┌───────────────────┐
│ S0 多轮对话    │────▶│ S1 爬取  S2 清洗  S3 提取 │────▶│ S4 数据库构建 │────▶│ S5 ITS  S6 图表  S7│
│ E1:策略师      │     │     E2:采集器 (并行裂变)    │     │ E3:架构师     │     │   E4:分析师        │
│ ⛔ User Gate   │     │ 🔄Auto  🔄Auto  🔄Auto  │     │ ⛔ User      │     │ ⛔User 🔄Auto ⛔User│
└───────────────┘     └───────────────────────┘     └─────────────┘     └───────────────────┘
                            ↕ E5:监管者 (全局监督)
```

> **v6.0 变更**: S0 从"范围确认"升级为"多轮需求对话"，E1 在 ProSpec 任务创建**之前**运行，输出 `requirement_analysis.md` 供 Planner 使用。

---

## 4. Council 协调协议

### 4.1 Handoff 交付链

```
E1 → E2: scope_report.md + region_list.json
E2 → E4: policy_fields.json + policy_fields.csv + extraction_coverage.md
E3 → E4: panel_data.csv / analysis_db.sqlite
E5 → all: advisory_{stage_id}.md, midcheck_{batch_id}.md, eval_{stage_id}.md
```

### 4.2 冲突仲裁

- 子专家间意见冲突 → E5 Supervisor 仲裁
- E5 与子专家僵持 → 升级 Circuit Breaker，触发用户介入

### 4.3 知识循环

```
E5 在 post-review 发现新模式
    ↓
eval_{stage_id}.md 末尾: ## New Learnings Discovered
    ↓
主 Agent (Orchestrator) 读取并决定是否追加到 knowledge/ 文件
    ↓
knowledge/ 更新后对 E5 的后续裂变实例可见
```

---

## 5. 变量模板

当使用 IEVBP Expert 创建新项目时，Planner 需要实例化以下变量:

```json
{
  "research_question": "{用户提供}",
  "procurement_type": "{国家集采/省际联盟集采/省级集采}",
  "procurement_item": "{药品通用名/耗材品类}",
  "lead_province": "{牵头省份，如四川}",
  "covered_regions": ["{参与省份列表}"],
  "intervention_date": "{YYYY-MM}",
  "outcome_variable": "{价格/采购量/市场份额/...}",
  "unit_of_analysis": "{药品通用名/ATC 分类/省份/...}",
  "time_unit": "{月度/季度}",
  "pre_period": "{干预前观测时长}",
  "post_period": "{干预后观测时长}",
  "data_sources": ["{数据来源列表}"],
  "geographic_scope": "{全国/省级/城市}",
  "control_variables": ["{控制变量列表}"],
  "extraction_schema": "{参见 extraction_schema.json — 每项目动态生成}",
  "council_mode": "hybrid"
}
```

---

## 6. 与其他 Expert 的关系

| Expert | 方法 | 可组合 |
| ------ | ---- | ------ |
| **IEVBP** (本 Expert) | ITS | 主力 |
| DID (规划中) | 双重差分 | 与 IEVBP 互补: 试点 vs 非试点 |
| RDD (规划中) | 断点回归 | 适用于阈值型政策 |
| PSM (规划中) | 倾向得分匹配 | 解决选择偏差 |

未来可将 IEVBP 的 S5 替换为 DID 或 RDD 模型，管道其余 Stage 复用。Expert Council 架构同样适用于其他 Expert。
