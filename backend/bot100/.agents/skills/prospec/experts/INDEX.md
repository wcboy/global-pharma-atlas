# ProSpec Experts Index

> 可插拔的领域专家研究路径库。每个 Expert 定义一套标准化的研究管道、评分标准和变量模板。
>
> 🆕 **Intent Router**: `intent_router.json` 提供自然语言意图识别，自动将用户输入路由到匹配的 Expert。

---

## 已注册 Experts

| ID | 名称 | 方法论 | Stages | 状态 | 对应工作流 |
| -- | ---- | ------ | ------ | ---- | ---------- |
| `IEVBP` | Implementation Effects of VBP Policies | ITS 分段回归 | 7 | ✅ Active | 2. 效果评价 |
| `COMPARATIVE_POLICY` | Cross-National Policy Text Comparison | 政策工具编码 + 内容分析 | 6 | ✅ Active | 1. 文本/比较研究 |
| `HE_EVAL` | Health Economic Evaluation | 决策树/Markov + BIA + PSA | 7 | ✅ Active | 3. 卫生经济学评价 |
| `INDUSTRY_DATA` | Pharmaceutical Industry Data Quantification | 多源数据整合 + 描述统计 | 6 | ✅ Active | 4. 行业数据量化 |
| `QUALITATIVE` | Qualitative Research Analysis | 扎根理论 + 主题分析 | 6 | ✅ Active | 5. 质性分析 |
| `SIMULATION` | Mechanism Analysis & Policy Simulation | 博弈论 / 系统动力学 | 6 | ✅ Active | 6. 机制与仿真 |
| `STAKEHOLDER` | Stakeholder Analysis | 权力-利益矩阵 + 网络分析 | 5 | ✅ Active | 7. 利益相关方分析 |
| `POLICY_METHODS` | Thesis D1 Method Skill Expert | D1 五类方法 Skill | 5 | ✅ Active | 8. 论文方法 Skill |
| `DRUG_PRICE_DB` | Thesis D2 Drug Price Database Expert | 来源发现 + 字段抽取 + 异常审计 | 5 | ✅ Active | 9. 药价数据库维护 |
| `POLICY_GRAPH` | Thesis D3 Policy Knowledge Graph Expert | 实体/关系/issue-resolution + 可视化 | 6 | ✅ Active | 10. Policy Graph |
| `INTEGRATED_POLICY_RESEARCH` | Thesis D4 End-to-End Policy Research Expert | 四角色编排 + D1/D2/D3 综合 | 6 | ✅ Active | 11. 综合研究流程 |

---

## 论文 Agent Skill 合同

运行时 Skill 清单位于 `../THESIS_AGENT_SKILLS.md`，来自论文 Ch4.2--4.4 与附录 A--D。Agentic Experts 在规划、路由、执行和审计时应优先使用其中的 12 个注册 Skill 名称；若需求无法映射到已注册 Skill，Router 必须上报 `capability_gap`，不能伪造能力。

---

## Expert 目录结构规范

每个 Expert 目录必须包含:

```
experts/{EXPERT_ID}/
├── EXPERT.md       # 研究路径定义 (方法论 + Stage 说明 + 变量模板)
├── pipeline.json   # Stage-Gate 管道 (JSON, 机器可读)
└── criteria.json   # Evaluator 评分标准 (4 维度 + 阈值 + anti-leniency)
```

---

## 如何添加新 Expert

1. 在 `experts/` 下创建 `{EXPERT_ID}/` 目录
2. 编写 `EXPERT.md` — 定义方法论内核和 Stage 序列
3. 编写 `pipeline.json` — JSON 格式的 Stage-Gate 管道
4. 编写 `criteria.json` — Evaluator 的评分维度和阈值
5. 在本文件 (`INDEX.md`) 中注册该 Expert

---

## Intent Router (意图路由) 🆕

**配置文件**: `intent_router.json`

**用途**: 将用户的自然语言输入自动路由到匹配的 Expert。

**三层路由逻辑**:
1. **Layer 0**: 显式指定检查 — 用户说 "用 IEVBP 分析..." 时直接使用指定专家
2. **Layer 1**: 关键词 + 语义模式匹配 — 加权计算置信度
3. **Layer 2**: LLM 消歧 — 多专家匹配时请求 LLM 判断

**Pre-Create 对话**:
- IEVBP 配置了 `pre_create.enabled = true`，匹配后会激活 E1 策略师进行 5 轮需求对话
- 其他 Expert 的 `pre_create.enabled = false`，直接进入 ProSpec 创建

**Python API**:
```python
from src.intent_router import IntentRouter

router = IntentRouter(bot_root="/path/to/BOT100")
match = router.match("我要分析集采政策效果")

print(match.expert_id)           # "IEVBP"
print(match.confidence)          # 0.7
print(match.requires_pre_create) # True
```

---

## 规划中的 Experts (方法论扩展)

| ID | 名称 | 方法论 | 适用场景 | 状态 |
| -- | ---- | ------ | -------- | ---- |
| `DID` | Difference-in-Differences | 双重差分 | 试点 vs 非试点政策评估 | 📋 Planned |
| `RDD` | Regression Discontinuity | 断点回归 | 阈值型政策 (如价格上限) | 📋 Planned |
| `PSM` | Propensity Score Matching | 倾向得分匹配 | 选择偏差修正 | 📋 Planned |
