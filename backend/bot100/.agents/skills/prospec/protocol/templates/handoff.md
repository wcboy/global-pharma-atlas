# Handoff — {project_slug}

Updated: {YYYY-MM-DD HH:MM}

---

## Current Stage

{Stage ID}: {Stage Name} — {status: pending/in_progress/review/done/failed/blocked_needs_human}

## DAG Status 🆕

```text
{DAG 可视化: 标注每个 Stage 的状态}
S1[✅] → S2[🔄] → S3[⏳] → S4[⏳] → S5[⏳] → S6[⏳]
                                                    ↘
                                                   S7[⏳]
```

## Completed in This Session

- {具体完成的工作项, 带文件路径}

## Remaining for Current Stage

- {未完成的工作项}

## Known Issues

- {已发现但未修复的问题, severity: critical/major/minor}

## Circuit Breaker Status 🆕

| Stage | retry_count | max_retries | status |
| ----- | ----------- | ----------- | ------ |
| {id} | {n} | {max} | {normal/blocked_needs_human} |

**Blocked Stages**: {列出 blocked_needs_human 的 Stage, 若无则 "None"}
**Last Escalation**: {最近一次熔断通知的时间和通道, 若无则 "N/A"}

## Dehydration Reports 🆕

| Stage | Profile File | Key Metrics |
| ----- | ------------ | ----------- |
| {id} | data_profile_{stage_id}.json | {rows}×{cols}, {null_pct}% null |

## Environment State

- **Working Dir**: {pwd}
- **Data Files**:
  - {path}: {row_count} rows, {col_count} cols
- **Git**: `{commit_hash}` — {commit_message}
- **Dependencies**: {any new packages installed in this session}

## Evaluator Feedback (if any)

- Stage {X}: {PASS/FAIL}, Score: {N}/100
  - Contract Review: {sufficient/insufficient}
  - Key: {主要反馈点}
- Golden Master Test: {triggered/not_triggered, result if triggered} 🆕

## Recommended Next Steps

1. {第一优先 — 最紧急/最阻塞的}
2. {第二优先}
3. {第三优先}

---

*下一个 session 的 Agent 读完此文件后应能在 5 步以内开始有效工作。*
