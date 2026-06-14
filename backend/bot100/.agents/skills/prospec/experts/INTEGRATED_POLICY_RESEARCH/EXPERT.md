# INTEGRATED_POLICY_RESEARCH — Thesis D4 End-to-End Policy Research Expert

> 领域: 综合医药政策研究 · 论文 D4 Agent 工作流
>
> 核心方法: Planner / Router / Executor / Evaluator 四角色闭环，组合 D1 方法、D2 药价数据和 D3 Policy Graph
>
> 标准管道: 6 Stages, 3 User Gates, 3 Auto Gates

## 1. 研究范式定义

INTEGRATED_POLICY_RESEARCH 面向复杂、多步骤医药政策研究问题。它不替代 D1/D2/D3 Expert，而是把它们编排为一个可回放工作流：先规划证据线，再路由到方法、数据和图谱能力，最后由 Evaluator 审计并生成带边界声明的综合报告。

## 2. 适用场景

- "从研究问题到政策分析报告跑一遍 Agent 流程"
- "综合医保谈判、商业健康险创新药目录和医保支付标准影响创新药可及性"
- "把药价矩阵、Policy Graph 和政策工具分类合成一份有证据链的报告"
- "做 Agent vs 单轮 LLM 的可回放对照材料"

## 3. 运行边界

- Planner 必须列出任务拓扑和 fallback。
- Router 只能选择注册 Skill 或明确 `capability_gap`。
- Executor 结果必须绑定证据和工具日志。
- Evaluator 必须阻止工程旁证被升级为完成结论。
