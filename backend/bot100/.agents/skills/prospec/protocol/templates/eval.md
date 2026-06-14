# Evaluator Assessment: {stage_id}

> Project: {project_slug} | Stage: {stage_name} | Date: {date}
>
> Evaluator Type: **Independent Subagent** (上下文与 Generator 完全隔离)
>
> Protocol Version: **v2.0** (异步契约 + 脱水验证 + Golden Master)

---

## Phase A: Sprint Contract 审查 🆕

### 契约充分性

- **Generator 的成功标准是否覆盖 criteria.json 要求**: ✅/❌
- **遗漏的验收条件**: {列出}
- **标准是否避重就轻**: {是/否, 说明}
- **Phase A 结论**: PASS / FAIL (Contract Insufficiency)

> 若 Phase A 判定为 FAIL, Phase B 可省略。Generator 需修订 Sprint Contract 后重新提交。

---

## Phase B: 产出物逐项检查

### {deliverable_1}

- **存在性**: ✅/❌
- **格式正确**: ✅/❌
- **内容验证** (通过脱水数据探查报告 🆕):
  - Shape: {rows}×{cols}
  - Null%: {per-field null rates}
  - Sample Sanity: {抽样内容是否合理}
  - MD5: {hash for reproducibility}
- **问题发现**: {如有}

### {deliverable_2}

- **存在性**: ✅/❌
- **格式正确**: ✅/❌
- **内容验证**: {实际检查结果}
- **问题发现**: {如有}

---

## 维度评分

| 维度 | 分数 | 阈值 | 通过 | 依据 |
| ---- | ---- | ---- | ---- | ---- |
| 数据完整性 | {0-100} | 65 | ✅/❌ | {具体依据} |
| 方法论严谨性 | {0-100} | 70 | ✅/❌ | {具体依据} |
| 可复现性 | {0-100} | 60 | ✅/❌ | {具体依据} |
| 产出规范性 | {0-100} | 60 | ✅/❌ | {具体依据} |

**加权总分**: {0-100}
**总体阈值**: 70
**裁决**: **PASS** / **FAIL**

---

## 详细意见

### 做得好的方面

1. {具体肯定}

### 必须改进的问题 (FAIL 时)

1. {问题 + 修复建议}

### 建议改进的方面 (即使 PASS 也要列至少 2 个)

1. {改进建议 1}
2. {改进建议 2}

---

## Golden Master Test 结果 🆕

- **是否触发**: {Yes (30% 概率命中) / No}
- **如果触发**:
  - 篡改内容: {P-value 改为 0.85 / narrative 保留"高度显著"}
  - Evaluator 检测结果: {DETECTED / MISSED}
  - 校准结论: {CALIBRATION_PASSED / CALIBRATION_FAILED}

---

## 结构化返回 (供 Generator 解析)

```json
{
  "stage_id": "{stage_id}",
  "verdict": "PASS/FAIL",
  "contract_review": {
    "sufficient": true,
    "gaps_found": []
  },
  "scores": {
    "data_integrity": 0,
    "methodological_rigor": 0,
    "reproducibility": 0,
    "output_quality": 0
  },
  "weighted_total": 0,
  "threshold_pass": true,
  "improvements_required": [],
  "critical_issues": [],
  "golden_master": {
    "triggered": false,
    "detected": null,
    "calibration": null
  },
  "evaluator_notes": ""
}
```
