---
name: nano_spec
description: "BOT100 专属的轻量级任务规范工具。创建 4 文档套件 (README.md, todo.md, doc.md, log.md) 来框定政策爬取、解析与 ITS 分析任务的边界。触发词：'create a spec', 'plan a task', 'nano-spec', '帮我规划', '创建任务'。"
trigger: "User says 'create a spec', 'plan a task', 'nano-spec', '帮我规划' | 描述复杂的多步骤政策分析任务 | ITS 模型构建前需要界定干预变量与输出格式"
entry_point: "Built-in agent behavior — no scripts required"
outputs: "tasks/{task-name}/ directory with 4 files"
---

# nano-spec: BOT100 任务规范管理器

Spec-driven thinking, nano-sized docs. 谋定而后动。

## Core Concept

```
tasks/{task-name}/
├── README.md   # Context: What & Why (研究背景、政策目标、数据范畴)
├── todo.md     # Plan: Tasks & Acceptance Criteria (爬取/解析/分析步骤 + 验收标准)
├── doc.md      # Output: Decisions & Technical Details (技术决策、模型参数)
└── log.md      # Journey: Daily progress & learnings (每日进展、发现的反爬陷阱)
```

## When to Trigger

**Auto-trigger signals:**
- User says "create a spec", "plan a task", "nano-spec", "帮我规划"
- 新增政策数据源需要设计完整的爬取→解析→导出管道
- ITS 分析前需要明确干预变量、控制变量和结果变量
- 任何涉及 3+ 步骤的政策数据获取任务
- 跨多数据源的对比分析需要协调定义

**Natural language triggers** (all equivalent):
- "帮我规划抓取某某网站的政策文件"
- "Plan the ITS analysis for drug pricing policy"
- "创建一个政策数据清洗的任务规范"

**Don't use when:**
- 简单的单文件分析或快速修复
- User explicitly wants to skip planning

## Actions

### 1. `create` — Create a new nano-spec

**Steps:**
1. If description is vague, ask clarifying questions:
   - 目标政策网站或数据源是什么？
   - 需要提取哪些政策元素（金额/时间/主体/条件）？
   - ITS 分析的干预节点 (intervention point) 是否已明确？
   - What's explicitly NOT in scope?
2. Create folder `tasks/{task-name}/` (kebab-case)
3. Generate all 4 files based on templates below
4. Summarize output:

```
Created nano-spec: tasks/{task-name}/
- README.md  (background, goals, scope)
- todo.md    (X tasks, Y acceptance criteria)
- doc.md     (technical decisions template)
- log.md     (initialized)

Next: Review and refine the generated spec
```

### 2. `status` — Check task progress

1. Read `tasks/{task-name}/todo.md` and `log.md`
2. Summarize: Completed vs total, blockers, last log entry

### 3. `update` — Update an existing spec

1. Read existing files in `tasks/{task-name}/`
2. Make requested updates
3. Add entry to `log.md` with today's date

## File Templates

### README.md (Context)
```markdown
# {Task Name}

## Background
{政策来源说明、研究需求、为什么需要自动化}

## Goals
- {Goal 1: 如自动抓取某站全量政策 PDF}
- {Goal 2: 如提取政策支持金额并汇总为标准 CSV}

## Scope

### In Scope
- {明确包含的数据源/年份/维度}

### Out of Scope
- {明确排除的内容 — be explicit}

## Dependencies
- [ ] {Dependency 1 - 如目标网站可达性已验证}

## Resources
- {目标站点 URL}
- {相关论文引用}
```

### todo.md (Plan)
```markdown
# TODO

## Research
- [ ] 确认目标站点反爬等级和数据格式
- [ ] 确定需提取的政策元素字段定义

## Implementation
- [ ] 编写/配置爬虫模块
- [ ] 设计 LLM Prompt 或正则提取策略
- [ ] 数据清洗与 CSV 导出
- [ ] ITS 回归模型构建与可视化

## Verification
- [ ] 抽样验证提取准确率
- [ ] 统计指标合理性检查 (P-value, CI)

---

## Acceptance Criteria

### Must Have
- [ ] {具体可衡量的标准}

### Nice to Have
- [ ] {可选优化}

### Out of Scope
- {不在本次任务验收范围内的内容}
```

### doc.md (Output)
```markdown
# {Task Name} - Technical Document

## Summary
{一段话概述方案与产出}

## Key Decisions

### Decision 1: {Title}
- **Options considered**: A, B, C
- **Chosen**: B
- **Rationale**: {Why B?}

## Technical Details

### Data Flow
{Fetcher → Parser → Aggregator → ITS Module → Channel Broadcaster}

### Implementation Notes
- {Note 1}

## Open Questions
- [ ] {Unresolved question}
```

### log.md (Journey)
```markdown
# Development Log

## {YYYY-MM-DD}

### Done
- Task created

### In Progress
- {What's ongoing}

### Blocked
- {What's stuck and why}

### Notes
- {Discoveries, anti-bot patterns, data format quirks}
```

## Core Principles

1. **Boundary first** — 编码前框定 scope
2. **Acceptance criteria** — 明确知道什么时候算"做完了"
3. **Decisions documented** — 供未来排查参考
4. **Progress logged** — 记录 blockers 和 discoveries
