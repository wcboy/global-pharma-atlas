# POLICY_GRAPH — Thesis D3 Policy Knowledge Graph Expert

> 领域: 政策知识库 · BOT050 Policy Graph · 论文 D3 抽取与可视化 Skill 包
>
> 核心方法: entity extraction -> relation extraction -> issue-resolution extraction -> visualization/review
>
> 标准管道: 6 Stages, 2 User Gates, 4 Auto Gates

## 1. 研究范式定义

POLICY_GRAPH 将论文附录 C 的实体、关系和 issue-resolution schema 接入 BOT050 物理对象。它面向政策材料包和 Policy Graph 场景，输出可追溯的实体、边、问题、成因、措施、预期结果和图谱展示。

### Skill 覆盖

- `skill_policy_entity_extraction`
- `skill_policy_relation_extraction`
- `skill_issue_resolution_extraction`
- `skill_policy_visualization`

## 2. 适用场景

- "抽取医保支付标准材料的政策实体和关系"
- "为商业健康险创新药目录场景补 issue-resolution 链"
- "检查 BOT050 source_refs、citations 和四段链完整率"
- "导出专家复核用 Policy Graph 图谱和问题—方案链"

## 3. 运行边界

- 每个节点、关系、issue 和 solution 必须能回到 quote、offset、citation 或 source_refs。
- 四段链缺段时标记 `partial_chain`，不能补写成完整链。
- 可视化不替代专家核验；导出必须保留未核验和待 OCR/补抽取状态。
- 与 BOT050 当前场景对象对齐，不另建无法写回的平行 schema。
