# IEVBP Policy Patterns Registry (v4.2 P3)

> Maintained by E5 Supervisor. Each entry is a **policy implementation pattern**
> that invalidates single-point ITS. When E5 detects one of these patterns in
> `policy_events.json` but the harness still declares a single `intervention_date`,
> E5 FAILs the S5 post-review.
>
> Format: PTRN-{NNN} | Detection | Why-it-matters | Corrective action

Evidence anchor: `projects/statin-vbp-its-replication/data/appendix/golden_master_comparison.md` §7.2

---

## PTRN-001: Staggered Rollout (分批落地)

**Definition**: 同一政策 (policy_id) 下不同企业在不同月份生效。

**Detection rule** (operational for `check_k6_temporal_validity.py`):
```
∃ policy_id P such that
    | distinct(effective_date where policy_id == P) | >= 2
```

**Example**: 国家集采 4+7 试点 2019-04 生效，但部分企业合同签约拖到 2019-05/06 才有真实采购流水。

**Why it matters**: 若 ITS 只用一个 t₀，staggered 企业在 `t₀..t₀+Δ` 窗口的低采购量会被误读为负跳变 β₂。

**Corrective action**: 使用多干预点 ITS，或在 `source_class` 打标上按真实首次采购月份逐企业动态生效；后者需在 E5 post-review 留痕。

**Precedent**: 口腔种植体省际联盟集采，各省拿到中标结果的时间相差 2-3 月。

---

## PTRN-002: Phased Expansion (分期扩围)

**Definition**: 初始试点政策后存在独立的扩围政策 (不同 policy_id)，两者覆盖不同企业/药品。

**Detection rule**:
```
∃ policy_id P1, P2, P1 ≠ P2,
    distinct(generic_name in P1) ∩ distinct(generic_name in P2) ≠ ∅
```

**Example 🔴 KEY**: 国家 4+7 集采 (2019-04, P1) + 扩围 (2019-09, P2)。瑞舒伐他汀在 P1 **未中选**，P2 才中选。若只用 t=15 (2019-04) 作为单一干预点，扩围中选企业在 t=15..20 尚未放量，v4.1 全时回溯打标会把它们错误归为"中选仿制"→ β₂ 符号翻转。

**Why it matters**: 这是 v4.2 P1 时序状态机 + P2 多干预点的**核心驱动证据**。参见 `projects/statin-vbp-its-replication/data/appendix/golden_master_comparison.md §2.3` (瑞舒中选仿制 DDDs β₂: 论文 +347.87 ↔ v4.1 复刻 -145.29, 符号翻转)。

**Corrective action**:
1. S3.5 产出的 `policy_events.json` 必须包含两条独立 `event`，分别对应 P1 (2019-04) 与 P2 (2019-09)。
2. S4 打标使用 `PolicyTimeline.classify(firm, ym, ...)` — 扩围中选企业在 2019-09 之前归为"未中选评价仿制"。
3. S5 `intervention_points: ["2019-04", "2019-09"]`，产出 (β₂_pilot, β₂_expansion) 两组独立估计。

**Anti-pattern**: 把扩围中选企业"提前"标为中选以"简化模型"。这正是 v4.1 栽的跟头。

---

## PTRN-003: Rolling Enrollment (滚动入池)

**Definition**: 企业进入同一政策的时间跨度 >6 个月，等效于没有单一 t₀。

**Detection rule**:
```
∃ policy_id P such that
    max(effective_date in P) - min(effective_date in P) >= 6 months
```

**Example**: 省际联盟种植体集采，安徽 2023-04 落地，福建 2023-08 落地，广东 2023-12 落地。若把它们统一在一个 t₀ 下，不同省份的实际 t 偏移 8 个月，回归残差会在每个省份的真实 t₀ 附近发生系统性跳变 — 对应 DW 偏离正常区间。

**Why it matters**: v4.1 statin 复刻出现 9/19 模型 DW>2.7 (负自相关强)，与论文的 3/16 形成显著落差，正是残差结构异常的体现。

**Corrective action**:
1. 拆为**省份级/企业级**的独立 ITS 模型，每个子模型使用各自的真实 t₀。
2. 或使用固定效应 + 时间事件哑变量代替统一 intervention dummy。

---

## PTRN-004: Dual Intervention (双重政策重叠)

**Definition**: 研究窗口内存在两个独立政策 (不同 policy_id) 且生效月份相近 (≤3 月)。

**Detection rule**:
```
∃ policy_id P1, P2, P1 ≠ P2, abs(effective_date(P1) - effective_date(P2)) <= 3 months
```

**Example**: 口腔种植耗材集采 (2023-04) + 医疗服务价格规范 (2023-05) 在同一时间段生效，β₂ 无法区分政策归因。

**Why it matters**: 违反 ITS 的"单一干预"识别前提。β₂ 混合了两政策效应，导致政策归因错误。

**Corrective action**:
1. 若政策可互相独立观察 → 使用多干预点 ITS，各自独立 β₂ᵢ。
2. 若不可分离 → 在 §5 局限性中明确声明无法区分，弱化结论。

---

## E5 K6 Reference Workflow

E5 在 S5 post_review 中调用 `scripts/e5_checks/check_k6_temporal_validity.py`:

```
Input:  policy_events.json + harness.instantiated_variables.intervention_points[]
Process:
  1. 遍历每条 PTRN-00X 的 Detection rule
  2. 若检测到匹配 → 检查 intervention_points[] 是否充分 (覆盖所有 effective_date)
  3. 不充分 → verdict = BLOCKED, 引用对应 PTRN-00X
  4. 充分但 harness 用 single → verdict = BLOCKED + 要求补 single_intervention_justification
Output: check_k6.json + eval_S5.md 中的 K6 小节
```

**Pass criteria**: 所有检测到的 pattern 都有对应的 `intervention_points[]` 条目；或所有 pattern 均不匹配。

**Fail actions**: E5 引用 PTRN 编号 + 指明需要新增的 intervention_point + 重跑 S5 要求。
