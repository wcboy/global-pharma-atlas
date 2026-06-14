# IEVBP Expert Council — Claude Code Integration Guide

> **Purpose**: Define how IEVBP Expert Council operates within Claude Code environment
>
> **Audience**: Claude Code agents and developers working with BOT100
>
> **Version**: 1.1 (2026-04-22) — v4.2 升级同步
> **Changes vs 1.0**: 新增 S3.5_POLICY_TIMELINE; 多干预点 ITS 默认; E5 K6 temporal_validity; HAC 对称披露 gate; 三层 Golden Master 锚点; S3 policy_facts 强制交叉

---

## 1. Expert Council Architecture

IEVBP uses a **5-sub-expert hybrid execution model**:

| Expert | Role | Mechanism | Stages |
|--------|------|-----------|--------|
| **E1** | Strategist | Role-Switch | S0 (Requirement Dialogue) |
| **E2** | Collector | True Fission | S1 (Scraping), S2 (Cleaning), S3 (LLM Extraction) |
| **E3** | Data Architect | Role-Switch | S4 (Database Construction) |
| **E4** | Analyst | Role-Switch | S5 (ITS Modeling), S6 (Visualization), S7 (Report) |
| **E5** | Supervisor | True Fission | Global supervision (Pre-brief, Mid-check, Post-review) |

---

## 2. Execution Mechanisms

### 2.1 Role-Switch (E1, E3, E4)

**When to use**: Interactive tasks requiring context continuity

**How it works**:
1. Load role definition from `.agents/skills/prospec/experts/IEVBP/council/{role}.md`
2. Inject role definition as system prompt
3. Execute within current session (no subagent spawn)
4. Maintain context across multiple turns

**Claude Code invocation**:
```python
# In Claude Code, use RoleSwitchOrchestrator
from harness import RoleSwitchOrchestrator

orchestrator = RoleSwitchOrchestrator(bot_root=".")
prompt = orchestrator.switch_to("IEVBP", "E1_strategist", stage_id="S0_REQUIREMENT_DIALOGUE")

# Inject prompt into your next message
```

**Example - E1 Requirement Dialogue**:
```
User: I want to analyze the policy effects of dental implant VBP

Claude (after role switch to E1):
[Executes 5-round dialogue protocol per E1_strategist.md]

Round 1: Policy type confirmation
Round 2: Time and region scope
Round 3: Scraping method selection
Round 4: Extraction dimension confirmation
Round 5: Deep analysis and requirement_report.md generation
```

### 2.2 True Fission (E2, E5)

**When to use**: Parallel execution or independent audit

**How it works**:
1. Prepare spawn prompt via orchestrator
2. Call Claude Code `Agent` tool with prompt
3. Subagent executes in isolated context
4. Return results to main session

**Claude Code invocation for E2**:
```python
# Prepare batch spawn
from harness import E2BatchOrchestrator

orchestrator = E2BatchOrchestrator(bot_root=".")
agent_params = orchestrator.create_agent_tool_call(
    batch_id=1,
    scope_report_path="scope_report.md",
    output_directory="data/",
)

# Use Agent tool (this is the actual Claude Code Agent tool)
Agent(
    subagent_type=agent_params["subagent_type"],
    description=agent_params["description"],
    prompt=agent_params["prompt"],
)
```

**Claude Code invocation for E5**:
```python
# Prepare E5 intervention
from harness import E5SupervisorOrchestrator

orchestrator = E5SupervisorOrchestrator(bot_root=".")

# Pre-brief (before stage starts)
prebrief_params = orchestrator.prepare_prebrief(stage_id="S1_SCRAPING")
Agent(**prebrief_params)

# Mid-check (after each batch)
midcheck_params = orchestrator.prepare_midcheck(
    batch_id=1,
    batch_results=[{"province": "北京", "status": "success", ...}],
)
Agent(**midcheck_params)

# Post-review (after stage completes)
postreview_params = orchestrator.prepare_postreview(
    stage_id="S3_LLM_EXTRACTION",
    deliverables=[{"file": "policy_fields.json", ...}],
)
Agent(**postreview_params)
```

---

## 3. Stage Execution Flow

### 3.1 Complete Pipeline (v4.2)

```
┌─────────────────────────────────────────────────────────────────┐
│ S0: Requirement Dialogue (E1, Role-Switch)                      │
│     → 5-round dialogue → requirement_analysis.md                │
│     v4.2: + hypothesis_table.csv (H-pos/H-null/H-agnostic)      │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ E5 Pre-brief for S1 (True Fission)                              │
│     → advisory_S1.md with warnings from knowledge               │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ S1-S3: Collection Pipeline (E2, True Fission)                   │
│     Batch 1 → E5 Mid-check → Batch 2 → ... → Batch 6           │
│     → policy_fields.json, policy_fields.csv                     │
│     v4.2: + policy_facts_crosscheck.json (P7, mandatory)        │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ E5 Post-review for S3 (True Fission)                            │
│     → eval_S3.md with verdict                                   │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ S3.5: Policy Timeline (E3, Role-Switch) — 🆕 v4.2 P1           │
│     → policy_events.json (schemas/policy_events.schema.json)   │
│     → PolicyTimeline.classify(firm, ym, ...) 替代 v4.1 静态打标 │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ E5 Post-review for S3.5 (K6 temporal_validity) — 🆕 v4.2 P3    │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ S4: Database Construction (E3, Role-Switch)                     │
│     → panel_data.csv (source_class 由 PolicyTimeline 打标)      │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ S5-S7: Analysis Pipeline (E4, Role-Switch)                      │
│     S5: Multi-intervention ITS → hac_flip_summary.json (P4)     │
│     S6: Visualization (per intervention point marker)           │
│     S7: Report (hac_disclosure_gate 硬约束 lost_significance)   │
│     → regression_results[_hac].csv, figures/, final_report.md   │
└─────────────────────────────────────────────────────────────────┘
```

### 3.2 E2 Batch Processing Detail

```
E2 Orchestrator (main session)
    │
    ├── Agent tool → Batch 1: [北京, 天津, 河北, 山西, 内蒙古, 辽宁]
    │       ├── asyncio crawl (5 concurrent)
    │       ├── serial clean
    │       └── serial LLM extraction
    │
    ├── E5 Mid-check (Agent tool, background)
    │       └── Sample 2-3 provinces, verify authority consistency
    │
    ├── Agent tool → Batch 2: [吉林, 黑龙江, 上海, 江苏, 浙江, 安徽]
    │       └── ...
    │
    └── ... (continue for all 6 batches)
```

---

## 4. Knowledge Integration

E5 Supervisor loads knowledge files for every intervention:

| File | Content | Usage |
|------|---------|-------|
| `LEARNINGS.md` | Historical lessons (LRN-001 to LRN-020) | Pre-brief warnings |
| `ERRORS.md` | Historical errors (ERR-001 to ERR-009) | Anti-pattern detection |
| `failure_logs.json` | Structured failure records (F001 to F012) | Pattern matching |
| `cleaning_playbook.md` | Cleaning rules + LLM extraction experience | Parameter validation |

**Knowledge is automatically loaded by E5SupervisorOrchestrator**.

---

## 5. Anti-Sycophancy Guarantees

E5 Supervisor is designed to be objective:

1. **Context Isolation**: True Fission ensures E5 has no "effort memory" of E1-E4
2. **Strict Prompt**: Prohibits vague positive statements like "overall looks good"
3. **Mandatory Improvements**: Even for PASS, must list at least 2 improvement points
4. **Knowledge References**: Every finding must reference knowledge ID (e.g., [F007], [LRN-008])
5. **Historical Pattern Matching**: Checks if deliverables reproduce known errors

---

## 6. Checklist Protocol

**E5 has exclusive write access to checklists**:

- E1-E4 can read checklists but CANNOT tick items
- Only E5 can call `checklist_manager.tick()`
- Every tick requires evidence

**Checklist files**: `checklists/checklist_S{0-7}.json`

---

## 7. Integration with HarnessRuntime

```python
from harness import HarnessRuntime

# Initialize with Expert Council
runtime = HarnessRuntime(
    data_dir="data/",
    api_config={"api_key": "...", "model": "deepseek-v3.2"},
    council_mode="hybrid",
    bot_root="/path/to/BOT100",
)

# Enable Expert Council for IEVBP
runtime.enable_expert_council(expert_group="IEVBP", project_dir="projects/my_project")

# Execute a stage (automatically selects mechanism)
response = runtime.execute_council_stage(
    ticket_id="ticket-001",
    stage_id="S0_REQUIREMENT_DIALOGUE",
    payload={"user_query": "Analyze dental implant VBP policy effects"},
)

# For True Fission stages, get Agent tool parameters
e2_params = runtime.prepare_e2_batch(batch_id=1)
e5_params = runtime.prepare_e5_intervention(mode="pre_brief", stage_id="S1_SCRAPING")

# Check status
print(runtime.get_council_status())
```

---

## 8. Standalone Mode (Outside Claude Code)

When running outside Claude Code (e.g., Telegram bot, MCP server):

```python
from harness import StandaloneSubagentSimulator

simulator = StandaloneSubagentSimulator(
    llm_config={
        "api_type": "openai",
        "api_key": "your-api-key",
        "base_url": "https://api.openai.com/v1",
        "model": "deepseek/deepseek-chat",
    },
    bot_root="/path/to/BOT100",
    max_concurrent=5,
)

# Spawn E2 batch
result = await simulator.spawn_e2_batch(
    batch_id=1,
    provinces=["北京", "天津", "河北"],
)

# Spawn E5 intervention
result = await simulator.spawn_e5_supervisor(
    mode="post_review",
    stage_id="S3_LLM_EXTRACTION",
    deliverables=[{"file": "policy_fields.json"}],
)
```

---

## 9. File Locations

```
.agents/skills/prospec/experts/IEVBP/
├── EXPERT.md                    # Expert Council overview
├── CLAUDE.md                    # This file
├── criteria.json                # Evaluation criteria
├── pipeline.json                # Stage definitions
├── council/
│   ├── E1_strategist.md         # E1 role definition
│   ├── E2_collector.md          # E2 role definition
│   ├── E3_data_architect.md     # E3 role definition
│   ├── E4_analyst.md            # E4 role definition
│   └── E5_supervisor.md         # E5 role definition
├── knowledge/
│   ├── LEARNINGS.md             # Historical lessons
│   ├── ERRORS.md                # Historical errors
│   ├── failure_logs.json        # Failure records
│   └── cleaning_playbook.md     # Cleaning rules
├── checklists/
│   └── checklist_S{0-7}.json    # Stage checklists
├── scripts/
│   ├── decision_functions.py    # Deterministic decision logic
│   ├── province_worker.py       # E2 province worker
│   └── e5_checks/               # E5 audit scripts
└── templates/
    ├── e2_spawn.md              # E2 spawn template
    └── e5_spawn.md              # E5 spawn template
```

---

## 10. Quick Reference

| Task | Method | Mechanism |
|------|--------|-----------|
| Start E1 dialogue | `switch_role("E1_strategist")` | Role-Switch |
| Run E2 batch | `prepare_e2_batch(batch_id)` → `Agent()` | True Fission |
| E5 Pre-brief | `prepare_e5_intervention("pre_brief", stage_id)` → `Agent()` | True Fission |
| E5 Mid-check | `prepare_e5_intervention("mid_check", stage_id, batch_id)` → `Agent()` | True Fission |
| E5 Post-review | `prepare_e5_intervention("post_review", stage_id, deliverables)` → `Agent()` | True Fission |
| Start E3 work | `switch_role("E3_data_architect")` | Role-Switch |
| Start E4 work | `switch_role("E4_analyst")` | Role-Switch |
| 🆕 Build timeline (S3.5) | `PolicyTimeline.from_json("data/policy_events.json")` | 直接调用 |
| 🆕 Classify row (S4) | `timeline.classify(firm, ym, generic, nature)` | 直接调用 |
| 🆕 K6 audit | `python3 scripts/e5_checks/check_k6_temporal_validity.py <project>` | CLI |
| 🆕 HAC symmetry (S5) | `python3 scripts/robustness_symmetry_check.py <project>` | CLI |
| 🆕 Facts crosscheck (S3) | `python3 scripts/policy_facts_crosscheck.py <project>` | CLI |

---

## 11. Troubleshooting

### "Expert Council not enabled"
Call `runtime.enable_expert_council(expert_group="IEVBP")` before using Expert Council methods.

### "Role not role-switch capable"
E2 and E5 use True Fission, not Role-Switch. Use `prepare_e2_batch()` or `prepare_e5_intervention()` instead.

### "Stage requires True Fission"
For S1-S3, use `prepare_e2_batch()` and invoke the Agent tool. The actual execution happens in the subagent.

### Knowledge files not found
Ensure `bot_root` points to the BOT100 directory containing `.agents/skills/prospec/`.

---

*Last updated: 2026-04-16*
*Version: 1.0*
