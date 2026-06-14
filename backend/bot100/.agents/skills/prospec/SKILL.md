---
name: prospec
version: "2.0"
description: "Harness-Driven Research Protocol v2.1 — 具备双轨引擎 (Working/Learning)。融合分离 Agent 架构、异步契约及 Golden Master 学徒校准。触发词：'/prospec', '/prospec-learn'。"
trigger: "User says '/prospec' (进入工作模式), '/prospec-learn' 或 '开启学习模式' (进入学徒校准模式) | 涉及实证研究或清洗规则提取任务"
entry_point: "Built-in agent behavior — 遵循 protocol/PROSPEC.md 与 protocol/LEARNING_MODE.md"
outputs: "projects/{project-slug}/ (spec.md + harness.json + handoff.md + log.md + data/)"
supersedes: "nano_spec (降级为 prospec --lite 模式)"
---

# ProSpec: Harness-Driven Research Protocol

> **进化路径**: nano-spec (4 文档规范) → ProSpec (Harness 驱动的研究协议)
> **设计灵感**: [Anthropic Effective Harnesses](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) + [Harness Design for Long-Running Apps](https://www.anthropic.com/engineering/harness-design-long-running-apps)
>
> 🆕 **ProSpec 支持双轨模式**:
> - **Working Mode (工作模式)**: SOT (State of the Art) 标准作业，基于预设 Expert 路径执行生产任务。
> - **Learning Mode (学习模式)**: 学徒校准模式。利用已完成的金标准 (Golden Master) 项目进行逆向工程、盲测复现与超克，提炼固化知识。

---

## 1. 协议概述

ProSpec 是一套面向**社会科学实证研究**的 Agent 驱动协议。它不只是写文档——它**驱动研究执行**。

### 三个核心进化 (相对 nano-spec)

| nano-spec | ProSpec v1.0 | ProSpec v2.0 |
| --------- | ------------ | ------------ |
| 4 文档规范 (被动) | Harness 引擎 (主动驱动) | + DAG 依赖调度 |
| 无跨 session 连续性 | `handoff.md` 结构化交接 | + Circuit Breaker 熔断 |
| 自评自审 | Generator-Evaluator 分离 | + Golden Master 校准 |
| 通用模板 | 可插拔 Expert 路径 | + 脱水验证 + 异步契约 |

### 目录结构

```
.agents/skills/prospec/
├── SKILL.md                # 本文件: 主协议
├── protocol/
│   ├── PROSPEC.md          # Harness 引擎规格 (三 Agent 行为定义)
│   └── templates/
│       ├── spec.md         # 研究规格书模板
│       ├── sprint.md       # Sprint 合同模板
│       ├── eval.md         # Evaluator 评估模板
│       └── handoff.md      # 跨 session 交接模板
├── experts/
│   ├── INDEX.md            # 专家路径索引
│   └── IEVBP/              # ⭐ Expert: VBP 政策实施效应研究 (Council v4.0)
│       ├── EXPERT.md       # Expert Council Charter (5-Expert 架构定义)
│       ├── pipeline.json   # Stage-Gate 管道 (含 council_owner + supervisor_hooks)
│       ├── criteria.json   # Evaluator 评分标准 (含 E5 质检维度)
│       ├── council/        # 🆕 Expert Council 角色定义
│       │   ├── E1_strategist.md      # 策略师 — 需求感知与检索策略
│       │   ├── E2_collector.md       # 采集器 — 省级并行爬取 + 清洗
│       │   ├── E3_data_architect.md  # 数据架构师 — 建库与接口
│       │   ├── E4_analyst.md         # 分析师 — 汇总与报告
│       │   └── E5_supervisor.md      # 监管者 — 知识注入质检
│       ├── scripts/        # 🆕 自动化脚本
│       │   ├── province_worker.py    # E2 省级批次并行爬取
│       │   ├── e5_knowledge_injector.py  # E5 知识注入 advisory 生成
│       │   └── e5_midcheck.py        # E5 mid-check 抽样审计
│       └── knowledge/      # 领域知识库 (failure_logs, cleaning_playbook 等)
└── (future: DID/, RDD/, PSM/ 等可插拔 Expert)
```

---

## 2. 三 Agent 架构

### 2.1 Planner (研究设计者)

**何时触发**:
- IntentRouter 匹配到 Expert 后（自然语言输入）
- 用户显式调用 `prospec create "<研究问题>"`

**执行步骤**:

1. **检查 pre_create 输出**:
   - 若存在 `requirement_analysis.md` → 读取结构化需求用于填充 spec.md
   - 若无 pre_create → 解析用户原始输入

2. **加载 Expert 配置**:
   - 从 `experts/INDEX.md` 确认 Expert 元信息
   - 加载 Expert 的 `pipeline.json` 标准管道

3. **创建项目文件**:
   - `spec.md` — 完整研究规格书（从 Expert 模板实例化）
   - `harness.json` — 所有 Stage 标记为 `"passes": false`
   - `handoff.md` — 初始化为空模板
   - `log.md` — 初始化

4. **⛔ Gate 0: 呈现 spec + Stage 列表 → 等待用户审批**

**关键约束**:
- Planner **只做**产品级设计（研究问题、变量定义、数据范围）
- **不做**实施细节（具体的 CSS 选择器、回归参数）
- 原因: "constrain on deliverables, let them figure out the path"

### 2.2 Generator (研究执行者)

**何时触发**: `prospec resume` 或用户批准 spec 后自动启动

**每次 Session 启动仪式** (Getting Up to Speed):

```
1. pwd → 确认工作目录
2. cat harness.json → 找到最高优先级的未完成 Stage
3. cat handoff.md → 了解上一个 session 留下了什么
4. tail -30 log.md → 近期进展
5. Sanity Check → 验证已有产出物是否完好
6. 开始工作 → 一次只做一个 Stage
```

**Sprint 合同: 异步契约模式** 🆕 (v2.0):

- Generator **单方面**撰写 Sprint Contract → 直接开始执行 (不等 Evaluator)
- Stage 完成后，Contract + 产出物一起交给 Evaluator
- Evaluator 执行**两段式打击**: Phase A 审查契约充分性 → Phase B 审查产出质量
- 好处: 砍掉一半过渡性 LLM 调用

**每个 Stage 结束时**:

1. `git commit` 描述性提交
2. 更新 `harness.json` 中对应 Stage 的 `status` 字段
3. 写入/覆盖 `handoff.md` — 做了什么、剩什么、下一步建议
4. 追加 `log.md` — 当日条目
5. 若 `dehydration_required=true` → 执行脱水协议，生成数据探查报告 🆕
6. 触发 Evaluator subagent (裂变)
7. 若 FAIL → `retry_count += 1`，达到 `max_retries` 则熔断 🆕

### 2.3 Evaluator (质量裁判 — 独立 Subagent ⭐)

**架构**: 通过 `sessions_spawn` 裂变为**完全独立的 subagent**

**为什么必须是独立 subagent** (Anthropic 工程博客原话):

> "When asked to evaluate work they've produced, agents tend to respond by
> confidently praising the work. Separating the agent doing the work from
> the agent judging it proves to be a strong lever."

独立 subagent 的三个优势:
- **上下文完全隔离** — Evaluator 没有 Generator 的"努力记忆"，不因同情放水
- **Prompt 独立调校** — 可以把 Evaluator 调得极其严苛，不影响 Generator 创造力
- **失败重试安全** — Evaluator 裂变失败不影响 Generator 工作状态

**裂变协议**: Generator 在 Stage 完成后触发:

```
sessions_spawn(task="""
你是独立的研究质量评审员 (Evaluator)。
你与 Generator 完全独立,不可被其说服。
[Sprint 合同内容 + criteria.json + 产出物路径]
按 4 维度打分 → 写入 eval_{stage_id}.md → 返回 PASS/FAIL
""")
```

**评估流程**:

1. 读取 Sprint 合同 — 明确"什么算做完了"
2. 加载 Expert 的 `criteria.json` — 获取评分维度和阈值
3. **实际检查产出物** (不是看 Generator 的自述):
   - 打开 CSV 验证行数/字段完整性
   - 运行脚本验证可执行性
   - 检查统计结果的合理性
4. 按维度打分 + 撰写详细意见 → 写入 `eval_{stage_id}.md`
5. 任意维度低于阈值 → **FAIL**，反馈给 Generator 修复
6. 全部通过 → 修改 `harness.json` 对应 Stage 的 `"passes": true`

**反馈流 (v2.0 含熔断)**:
- PASS → DAG 拓扑排序 → auto_advance 或 ⛔ user_approval
- FAIL + `retry_count < max_retries` → 修复 → 再次裂变 Evaluator
- FAIL + `retry_count >= max_retries` → 🚨 **Circuit Breaker 熔断**
  - `status = "blocked_needs_human"`
  - 通过 `omni_channel` 发送求救信号 (Telegram/飞书)
  - Generator 完全停止，等待人工介入

**防宽容机制**:
- 评估 prompt 中明确标注: "你是严苛的学术审稿人,发现问题是你的本职工作"
- 禁止使用 "overall looks good" 类表述
- 要求列出**至少 2 个**可改进点，即使通过
- 🆕 **Golden Master Test**: 对 `golden_master_eligible` Stage，30% 概率用篡改数据校准 Evaluator
- 完整裂变调用规范见 `protocol/PROSPEC.md` §4-§8

---

## 2.4 Intent Router (意图路由) 🆕

### 2.4.1 概述

Intent Router 是 ProSpec 的**自然语言入口层**，负责将用户的自然语言输入路由到合适的 Expert。

**触发时机**: 用户输入包含研究需求相关的关键词时，无需显式说 `/prospec`

### 2.4.2 三层路由逻辑

```
用户输入: "我要分析集采政策效果"
         ↓
┌─────────────────────────────────┐
│ Layer 0: 显式指定检查            │
│ "用 IEVBP 分析..." → 直接使用    │
└─────────────┬───────────────────┘
              ↓ 未显式指定
┌─────────────────────────────────┐
│ Layer 1: 关键词 + 语义模式匹配   │
│ "集采" + "效果" → IEVBP (0.8)   │
└─────────────┬───────────────────┘
              ↓ 多专家匹配
┌─────────────────────────────────┐
│ Layer 2: LLM 消歧               │
│ 选择最匹配的专家                 │
└─────────────────────────────────┘
```

### 2.4.3 Pre-Create 对话机制

当匹配到的 Expert 配置了 `pre_create.enabled = true` 时：

```
IntentRouter.match() → IEVBP
    ↓
检查 pre_create.enabled = true
    ↓
激活 pre_create agent (E1_strategist)
    ↓
执行 5 轮对话 → 输出 requirement_analysis.md
    ↓
用户确认 → Planner 创建 ProSpec 任务
```

**当前启用 pre_create 的 Expert**:
- **IEVBP**: E1 策略师执行 5 轮需求对话

**其他 Expert**: 直接进入 ProSpec 创建流程

### 2.4.4 配置文件

**路径**: `experts/intent_router.json`

**核心字段**:
- `trigger_keywords`: 三级关键词 (primary/secondary/tertiary)
- `semantic_patterns`: 正则语义模式
- `pre_create`: 预创建对话配置

### 2.4.5 Python API

```python
from src.intent_router import IntentRouter

router = IntentRouter(bot_root="/path/to/BOT100")
match = router.match("我要分析集采政策效果")

print(match.expert_id)           # "IEVBP"
print(match.confidence)          # 0.8
print(match.requires_pre_create) # True
```

---

## 2.5 Expert Council 模式 🆕 (v4.0)

### 2.5.1 概述

Expert Council 是对 §2 三 Agent 架构的**增量升级**，不是替代。原有的 Planner/Generator/Evaluator 三角关系保持不变；Council 在 Generator 层增加了**角色分工和并行化**能力。

**核心变化**:
- Generator 不再是"一个人干所有 Stage"，而是由 5 个专家按 Stage 分工
- Evaluator 升级为 **E5 Supervisor** — 不仅评分，还基于知识库进行前瞻性干预

### 2.5.2 五专家角色

| 角色 | 代号 | 执行方式 | 职责 |
|------|------|---------|------|
| Strategist | E1 | Role-Switch | 需求感知、检索策略制定、研究范围确认 |
| Collector | E2 | **True Fission** (省级并行) | 政策爬取、文本清洗、LLM 提取 |
| DataArchitect | E3 | Role-Switch | 数据库建模、接口对齐、ETL |
| Analyst | E4 | Role-Switch | 数据汇总、ITS 分析、可视化、报告 |
| Supervisor | E5 | Role-Switch + Hooks | 知识注入、mid-check 抽样、post-review 评估 |

### 2.5.3 混合执行模型

**Role-Switch** (E1/E3/E4): 同一 Agent 切换角色，串行执行。
- 适用于交互密集、决策密集的 Stage
- 低并发开销，共享上下文

**True Fission** (E2): `sessions_spawn` 裂变为独立 subagent，按省份批次并行。
- 适用于 I/O 密集、可分治的爬取任务
- `fission_config` 定义批次大小和并发度
- 批次产出物由 E5 mid-check 审计后合并

### 2.5.4 E5 Supervisor 三钩子协议

E5 在每个 Stage 的执行前/中/后植入质量干预点:

```
┌─ Pre-brief (Advisory) ──────────────────────┐
│ e5_knowledge_injector.py → advisory_{stage}.md │
│ 从 knowledge/ 提取与当前 Stage 相关的教训和警告   │
│ Generator 读取后开始执行 (不阻塞)                │
└─────────────────────────────────────────────┘
         ↓ Generator 执行中
┌─ Mid-check (Advisory/Blocking) ────────────┐
│ e5_midcheck.py 抽样审计批次产出物              │
│ Level A: 自动修复建议 (Advisory)               │
│ Level B: 严重偏差 → 阻塞 + 人工介入            │
└─────────────────────────────────────────────┘
         ↓ Generator 完成
┌─ Post-review (Blocking) ────────────────────┐
│ 传统 Evaluator 评审 (§2.3 不变)               │
│ 叠加 E5 知识增强: 历史错误模式匹配、Anti-pattern │
│ 必须 PASS 才能推进                             │
└─────────────────────────────────────────────┘
```

### 2.5.5 Council 各脚本说明

| 脚本 | 触发者 | 用途 |
|------|--------|------|
| `scripts/province_worker.py` | E2 | 按批次并行爬取 31 省政策 (6 批 × ~6 省) |
| `scripts/e5_knowledge_injector.py` | E5 Pre-brief | 自动生成 `advisory_{stage}.md` |
| `scripts/e5_midcheck.py` | E5 Mid-check | 省份-权威一致性、文件大小、JSON 合规、覆盖率抽检 |

### 2.5.6 pipeline.json 扩展字段

每个 Stage 新增:
- `council_owner`: `"E1"` ~ `"E4"` — 标记由哪个专家执行
- `supervisor_hooks.pre_brief` / `mid_check` / `post_review`: E5 干预行为配置
- `fission_config` (仅 E2): `batch_size`, `max_concurrent`, `merge_strategy`

> [!IMPORTANT]
> Council 模式**向下兼容**: 如果 Expert 没有定义 `council/` 目录，默认退回 §2 的单一 Generator 模式执行。

---

## 3. 结构化文件规范

### 3.1 harness.json (Sprint 追踪)

```json
{
  "project": "vbp-price-effect-2024",
  "expert": "IEVBP",
  "version": "1.0",
  "created": "2026-04-01",
  "stages": [
    {
      "id": "S1_LITERATURE",
      "name": "文献综述与假设构建",
      "status": "pending",
      "passes": false,
      "sprint_contract": null,
      "eval_score": null,
      "gate_type": "user_approval",
      "deliverables": ["literature_review.md", "hypotheses.json"]
    }
  ]
}
```

> [!WARNING]
> **Generator 只能修改**: `status` (pending → in_progress → review → done/failed), `sprint_contract` (路径)
> **Evaluator 只能修改**: `passes` (false → true), `eval_score` (数值)
> **两者都不能**: 删除 Stage、修改 deliverables 列表、更改 gate_type

### 3.2 handoff.md (跨 Session 交接)

```markdown
# Handoff — {project-slug}
Updated: {YYYY-MM-DD HH:MM}

## Current Stage
{Stage ID + Name}

## What Was Done
- {具体完成的工作项}

## What Remains
- {未完成的工作项}

## Known Issues
- {已发现但未修复的问题}

## Environment State
- Server: {running/stopped}
- Data files: {path + row count}
- Git: {latest commit hash}

## Recommended Next Steps
1. {第一优先}
2. {第二优先}
```

### 3.3 Gate 类型

| Gate 类型 | 行为 | 适用 Stage |
| --------- | ---- | ---------- |
| `user_approval` | ⛔ 必须用户手动确认 | S1 文献综述, S5 ITS 建模, S7 报告 |
| `auto_advance` | Evaluator 通过后自动推进 | S2 数据采集, S3 解析, S4 清洗, S6 可视化 |

---

## 4. ProSpec 命令

| 快捷指令 / 命令 | 唤起模式 | 行为说明 |
| ---- | ---- | ---- |
| `/prospec` 或 `prospec create "<问题>"` | 🟢 **工作模式 (Working)** | 默认模式 (Planner)。根据您给定的全新研究问题，匹配 Expert 并生成 harness 开启执行。 |
| `/prospec-resume` 或 `prospec resume` | 🟢 **工作模式 (Working)** | Generator 模式。当中途中断或休息后，使用此词继续推进下一个 Pending 状态的 Stage。 |
| `/prospec-learn` 或 `prospec calibrate --gm <项目名>` | 🟠 **学习模式 (Learning)** | 学徒校准模式。明确指示我们要利用已有金标准项目，逆向拆解并突破当前的清洗与分析瓶颈。 |
| `/prospec-status` | ⚪ 状态查询 | 读取当前 `harness.json` 的完成度和 Stage 卡点，展示进度表。 |
| `prospec eval` | ⚪ 状态查询 | 手动触发 Evaluator 对当前 Stage 评审 |
| `prospec handoff` | ⚪ 状态查询 | 手动生成/更新 handoff.md |
| `prospec --lite "<任务>"` | 🟢 **工作模式 (Working)** | Nano-spec 兼容模式 (4 文档, 无 Harness) |

---

## 5. nano-spec 兼容性

nano-spec **不废弃**，降级为 ProSpec 的 `--lite` 模式:

- `prospec --lite` = 原来的 nano-spec (README + todo + doc + log)
- 适用于 3 步以内的轻量任务
- 不需要 Expert、不需要 Harness、不需要 Evaluator

旧的 `nano_spec/SKILL.md` 保留但其 trigger 降低优先级，ProSpec 优先匹配。

---

## 6. 核心原则 (进化自 nano-spec 4 原则)

1. **Boundary First** — 编码前框定 scope (继承)
2. **Acceptance Criteria** — 明确什么时候算"做完了" (继承)
3. **Decisions Documented** — 供未来排查参考 (继承)
4. **Progress Logged** — 记录 blockers 和 discoveries (继承)
5. **🆕 Harness-Driven** — 协议驱动执行，不是被动文档
6. **🆕 Separation of Concerns** — Generator 不自评，Evaluator 不执行
7. **🆕 Structured Handoff** — 跨 session 用文件交接，不依赖 compaction
8. **🆕 Expert-Guided** — 领域知识固化为可复用的研究路径
9. **🆕 Knowledge-Grounded Supervision** — E5 的每次干预都必须引用知识库条目 (v4.0)
10. **🆕 Fission Accountability** — 裂变 subagent 的产出物必须可独立审计和溯源 (v4.0)

