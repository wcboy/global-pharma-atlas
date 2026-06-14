# Sprint Contract: {stage_id}

> Project: {project_slug} | Stage: {stage_name} | Date: {date}
>
> **模式: 异步契约 (v2.0)** — Generator 单方面撰写后直接执行，Evaluator 事后两段式审查

---

## Generator 单边提案

### 计划工作项

1. {具体工作项 1}
2. {具体工作项 2}
3. {具体工作项 3}

### 成功标准

- [ ] {可验证的完成条件 1}
- [ ] {可验证的完成条件 2}
- [ ] {可验证的完成条件 3}

### 预期产出

| 文件 | 格式 | 说明 |
| ---- | ---- | ---- |
| {file_1} | {format} | {description} |
| {file_2} | {format} | {description} |

### 脱水验证计划 🆕

- [ ] dehydration_required: {true/false}
- [ ] 若 true: 将对以下文件执行数据探查脚本
  - {file_path_1}: `pandas describe() + info() + sample(5)`
  - {file_path_2}: 同上
- [ ] 探查报告将写入 `data_profile_{stage_id}.json`

### 预估耗时

{X 小时 / Y 个 session}

---

## Evaluator 事后审查 (由 Evaluator subagent 填写)

### Phase A: 契约充分性审查 🆕

- **契约是否充分**: ✅/❌
- **遗漏的 criteria.json 要求**: {列出}
- **成功标准是否避重就轻**: {是/否 + 说明}
- **Phase A 结论**: PASS / FAIL (Contract Insufficiency)

### Phase B: 产出物质量审查

- {若 Phase A FAIL, 此部分可省略}
- **各维度分数**: 见 `eval_{stage_id}.md`

---

*Generator 提交: {date}*
*Evaluator 审查: {date} (事后)*
