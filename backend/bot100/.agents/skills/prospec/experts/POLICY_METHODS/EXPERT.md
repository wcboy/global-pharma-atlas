# POLICY_METHODS — Thesis D1 Method Skill Expert

> 领域: 医药政策研究方法 · 论文 D1 方法学 Skill 包
>
> 核心方法: policy text analysis + cross-country comparison + stakeholder analysis + policy instrument classification + policy evaluation
>
> 标准管道: 5 Stages, 2 User Gates, 3 Auto Gates

## 1. 研究范式定义

POLICY_METHODS 把论文附录 A 的五个 D1 方法学 Skill 作为统一研究路径使用。它适合处理单份或多份政策材料，并把常见政策研究方法输出为可审计的结构化对象。

### Skill 覆盖

- `skill_policy_text_analysis`: content / context / process / actors 四维抽取。
- `skill_cross_country_comparison`: 跨国或跨地区比较矩阵，保留 NULL/N/A reason。
- `skill_stakeholder_analysis`: 主体、立场、影响力和资源结构化。
- `skill_policy_instrument_classification`: mandatory / authority / treasury / nodality / organization 五类政策工具分类。
- `skill_policy_evaluation`: implementation / mechanism / context 三维评估。

## 2. 适用场景

- "对这份医保政策做 content/context/process/actors 分析"
- "把政策条款按政策工具分类"
- "做跨国药品支付政策比较"
- "识别利益相关方并输出权力-利益矩阵"
- "基于实施数据评估政策效果和机制"

## 3. 运行边界

- 只把有证据的字段写成结论；缺证据返回 `needs_review` 或 `NULL + reason`。
- 政策工具分类必须绑定条款位置和原文片段。
- 跨国比较不自动把制度不可比项写成同类指标。
- 评估类输出必须区分 observed / plausible / hypothetical。

## 4. 标准输出

每次运行至少输出:

- `method_skill_plan.json`
- 对应 Skill 的结构化 JSON/CSV 产物
- `evidence_register.json`
- `evaluation_audit.md`
- `method_report.md`
