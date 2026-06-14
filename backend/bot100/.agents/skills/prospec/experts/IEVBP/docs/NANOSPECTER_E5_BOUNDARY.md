# NanoSpecter vs E5 Supervisor: 边界与适用场景

> 本文档明确 NanoSpecter 与 E5 Supervisor 两个验证系统的职责边界与适用场景。
> 
> 生成时间: 2026-04-16
> 相关 Issue: [LAM-6](mention://issue/c78fc98a-df13-46dc-a8fd-62b2644429e7)

---

## 一句话总结

| 系统 | 定位 |
|------|------|
| **E5 Supervisor** | ProSpec 任务内的**专职质检员**，真裂变执行，与 E1-E4 协同 |
| **NanoSpecter** | 通用**便携验证守护进程**，可独立使用，不依赖 ProSpec 协议 |

---

## 架构对比

```
┌─────────────────────────────────────────────────────────────────┐
│                      ProSpec 任务流程                            │
│                                                                  │
│   ┌──────────┐     ┌──────────┐     ┌──────────────────────┐    │
│   │ E1-E4    │────▶│ E5       │────▶│ harness.json         │    │
│   │ 执行     │     │ Post-    │     │ status update        │    │
│   │          │     │ review   │     └──────────────────────┘    │
│   └──────────┘     └──────────┘                                  │
│        │                │                                        │
│        │                │ 真裂变 (sessions_spawn)                │
│        │                ▼                                        │
│        │         ┌──────────────┐                                │
│        │         │ E5 Agent     │                                │
│        │         │ (独立上下文)  │                                │
│        │         └──────────────┘                                │
│        │                                                        │
└────────┼────────────────────────────────────────────────────────┘
         │
         │ 独立于 ProSpec 协议
         ▼
┌─────────────────────────────────────────────────────────────────┐
│                       NanoSpecter                               │
│                                                                  │
│   ┌─────────────────────┐     ┌──────────────────────────────┐  │
│   │ verify()            │────▶│ interrupt_handler.py         │  │
│   │ milestone check     │     │ soft/hard/escalate           │  │
│   └─────────────────────┘     └──────────────────────────────┘  │
│                                                                  │
│   特点:                                                          │
│   - 零外部依赖 (portable)                                        │
│   - 专家无关 (loads criteria dynamically)                       │
│   - 知识感知 (references LEARNINGS, ERRORS)                     │
│   - 不需要 sessions_spawn                                       │
└─────────────────────────────────────────────────────────────────┘
```

---

## 功能对比

| 维度 | E5 Supervisor | NanoSpecter |
|------|--------------|-------------|
| **执行环境** | 需要 `sessions_spawn` 真裂变 | 内置，无需外部依赖 |
| **知识库加载** | 全量加载 `knowledge/` | 动态加载专家特定 criteria |
| **中断能力** | 通过 ProSpec 协议 (blocking) | 三级中断 (soft/hard/escalate) |
| **适用范围** | IEVBP Expert (ProSpec 任务内) | 所有 BOT100 Experts (通用) |
| **触发方式** | Stage 完成 / 批次完成 | 任意 milestone checkpoint |
| **依赖 ProSpec** | **是** (通过 harness.json 集成) | **否** (独立运行) |
| **评估模式** | pre_brief, mid_check, post_review | checkpoint, gate, final |
| **评估标准** | `criteria.json` (E5 dimensions) | `specter-criteria.md` (milestones) |

---

## 适用场景指南

### 使用 E5 Supervisor 的场景

✅ **推荐使用 E5 当：**

1. **正在执行 ProSpec 任务**
   - E5 是 ProSpec 协议的标准质检员
   - 通过 `supervisor_hooks` 自动触发
   - 评估结果写入 `harness.json`

2. **需要完整的知识注入**
   - E5 加载完整的 `knowledge/` 目录
   - 可引用 `LEARNINGS.md`, `ERRORS.md`, `failure_logs.json`

3. **需要与 E1-E4 协同**
   - E5 可以向 E2 发送 advisory 警告
   - E5 可以阻断 E4 的执行 (post_review FAIL)

4. **需要 ProSpec 级别的状态管理**
   - 自动管理 `retry_count`
   - 触发 `circuit_breaker` 熔断

**示例调用：**
```python
# 通过 HarnessRuntime
runtime = HarnessRuntime(council_mode="hybrid")
runtime.enable_expert_council(expert_id="IEVBP")

# Pre-brief
e5_params = runtime.prepare_e5_intervention(
    mode="pre_brief",
    stage_id="S3_LLM_EXTRACTION"
)

# Post-review
e5_params = runtime.prepare_e5_intervention(
    mode="post_review",
    stage_id="S3_LLM_EXTRACTION",
    deliverables=[{"file": "policy_fields.json"}]
)
```

---

### 使用 NanoSpecter 的场景

✅ **推荐使用 NanoSpecter 当：**

1. **非 ProSpec 任务的质量检查**
   - 独立脚本执行后的验证
   - CI/CD 流水线中的质量门禁
   - 实时监控场景

2. **轻量级验证需求**
   - 不需要真裂变
   - 不需要完整知识注入
   - 快速 milestone 检查

3. **专家无关的通用验证**
   - 可用于任意专家 (IEVBP, HE_EVAL, etc.)
   - 动态加载专家特定的 criteria

4. **嵌入式验证**
   - 集成到其他工具中
   - 作为子模块调用

**示例调用：**
```python
from src.nanospecter import NanoSpecter

# 初始化
specter = NanoSpecter(
    expert_id="IEVBP",
    project_path="/path/to/project"
)

# 验证 milestone
result = specter.verify(
    milestone_id="S3-M1",
    mode="checkpoint"
)

# 检查是否需要中断
if result.should_interrupt:
    specter.interrupt(
        reason=result.failure_reason,
        interrupt_type=result.interrupt_type
    )
```

---

## 协作关系

### E5 与 NanoSpecter 可以同时使用

```
ProSpec 任务执行流程:
┌──────────────────────────────────────────────────────────────┐
│  S1_SCRAPING → S2_CLEANING → S3_LLM_EXTRACTION               │
│       │              │              │                        │
│       │              │              ├── E5 pre_brief ────────┤
│       │              │              ├── E5 mid_check ────────┤
│       │              │              └── E5 post_review ──────┤
│       │              │                                        │
│       └──────────────┴──────────────┘                        │
│                      │                                        │
│                      ▼                                        │
│              NanoSpecter.verify("S3-M3")  ← 独立抽检         │
└──────────────────────────────────────────────────────────────┘
```

**协作模式：**

| 模式 | E5 | NanoSpecter | 说明 |
|------|-----|-------------|------|
| **主从模式** | 主 | 从 | E5 执行主流程，NanoSpecter 做随机抽检 |
| **并行模式** | 并行 | 并行 | 两者独立运行，结果汇总 |
| **备份模式** | 主 | 备份 | E5 失败时，NanoSpecter 提供备用验证 |

---

## 不冲突，互补关系

**结论：E5 与 NanoSpecter 不冲突，是互补关系。**

| 场景 | 推荐使用 |
|------|---------|
| ProSpec 任务 (IEVBP) | E5 Supervisor (通过 harness.json 集成) |
| 非 ProSpec 任务 | NanoSpecter (独立调用) |
| CI/CD 质量门禁 | NanoSpecter (无需 sessions_spawn) |
| 实时监控 | NanoSpecter (轻量级) |
| 完整知识增强评估 | E5 Supervisor |

---

## 技术细节

### E5 Supervisor 的评估维度 (来自 criteria.json)

```json
{
  "E5_supervisor_dimensions": {
    "checks": [
      {"id": "E5-K1", "name": "已知反模式复现检测"},
      {"id": "E5-K2", "name": "Pre-brief 遵循度"},
      {"id": "E5-K3", "name": "参数合规性"},
      {"id": "E5-K4", "name": "幻觉模式检测"},
      {"id": "E5-K5", "name": "搜索补全可信度"}
    ],
    "mid_check_criteria": [
      {"id": "E5-M1", "name": "Province-Authority 一致性"},
      {"id": "E5-M2", "name": "文件大小分布异常检测"},
      {"id": "E5-M3", "name": "JSON 解析合规"},
      {"id": "E5-M4", "name": "Guaranteed Sampling"},
      {"id": "E5-M5", "name": "搜索补全后审计"}
    ]
  }
}
```

### NanoSpecter 的中断规则 (来自 specter-criteria.md)

```
Suspicion Levels:
- 0-5:   Continue, log warnings
- 6-9:   Pause batch, request E5 review
- 10-14: Soft interrupt, block stage
- 15:    Hard interrupt, escalate to human
```

---

## 注意事项

### ⚠️ Potential Overlap

以下文件存在功能重叠，需要注意同步：

```
.agents/skills/prospec/experts/IEVBP/
├── criteria.json           # E5 评分维度
├── specter-criteria.md     # NanoSpecter 检查项
└── specter-criteria-e3.md  # E3 专项检查 (未完成)
```

**解决方案：**
- 使用 `scripts/criteria_sync.py` 保持同步
- 优先从 `pipeline.json` + `criteria.json` 自动生成 `specter-criteria.md`

---

## 参考资料

- ProSpec 协议: `.agents/skills/prospec/protocol/PROSPEC.md`
- E5 Supervisor 定义: `.agents/skills/prospec/experts/IEVBP/council/E5_supervisor.md`
- NanoSpecter 核心: `src/nanospecter/core.py`
- Criteria 同步工具: `scripts/criteria_sync.py`

---

*本文档由代码审查自动生成，如有更新请同步修改。*
