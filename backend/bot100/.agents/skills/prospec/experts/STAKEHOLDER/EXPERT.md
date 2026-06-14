# STAKEHOLDER — Expert on Stakeholder Analysis

> **领域**: 利益相关方分析 · 权力-利益矩阵 · 政策网络分析
>
> **核心方法**: 利益相关方识别 → 权力-利益映射 → 立场-影响力分析 → 政策建议
>
> **标准管道**: 5 个 Stage, 2 个 User Gate, 3 个 Auto Gate

---

## 1. 研究范式定义

### 什么是 STAKEHOLDER

STAKEHOLDER 是一套标准化的利益相关方分析路径，用于系统性地**识别政策利益相关方**，评估其权力、利益、立场和影响力，构建利益相关方互动网络，为政策设计和推行策略提供依据。

### 方法论内核

**多维度利益相关方映射**:

1. **识别与分类**: 穷举政策相关的个人、组织和群体
2. **权力-利益矩阵 (Power-Interest Grid)**: Mitchell et al. (1997) 分类框架
   - 权力 (Power): 影响政策的能力
   - 合法性 (Legitimacy): 利益诉求的正当性
   - 紧迫性 (Urgency): 诉求的时间敏感度
3. **立场分析 (Position Mapping)**: 支持-反对-中立光谱
4. **影响力网络**: 利益相关方间的联盟、对抗和信息流
5. **策略建议**: 针对不同类型利益相关方的沟通与管理策略

### 适用场景

- "集采政策推行中各利益相关方的态度与影响力分析"
- "医保支付改革的利益格局与推进策略"
- "DRG/DIP 改革中医院、医保、药企的博弈格局"
- 任何需要理解政策利益格局、识别关键支持者/反对者的研究

---

## 2. 标准管道 (5 Stages)

```
S1 设计+识别   S2 数据收集   S3 分析映射   S4 网络+策略   S5 报告
───⛔──▶────🔄──▶────🔄──▶────⛔──▶────🔄──▶
  User      Auto      Auto      User      Auto→User
```

### S1: 研究设计与利益相关方识别

**目标**: 确定分析框架、穷举利益相关方、初步分类

**识别方法**:
- 政策文本中提及的主体
- 文献中的利益相关方列表
- 雪球法 (从已知主体扩展)
- 结构化头脑风暴

**产出物**:
- `research_design.md` — 研究设计 (政策背景/分析框架/范围)
- `stakeholder_registry.json` — 利益相关方清单 (名称/类型/角色/初始分类)

**Gate**: ⛔ User Approval

### S2: 利益相关方数据收集

**目标**: 收集各利益相关方的立场、利益诉求和影响力证据

**协作 Skills**: `web_scraping`, `deep_research`, `doc_processing`

**数据来源**:
- 政策文件中的利益表述
- 公开报道和评论
- 访谈/问卷数据 (若有)
- 行业报告和年报

**产出物**:
- `stakeholder_profiles/` — 各利益相关方档案目录
- `evidence_table.csv` — 证据表 (利益相关方 × 立场 × 证据来源)

**Gate**: 🔄 Auto Advance

### S3: 分析与映射

**目标**: 构建权力-利益矩阵、立场光谱和属性评分

**分析框架**:

| 维度 | 评分 (1-5) | 说明 |
| ---- | ---------- | ---- |
| 权力 (Power) | 1-5 | 影响政策结果的能力 |
| 利益 (Interest) | 1-5 | 受政策影响的程度 |
| 立场 (Position) | -2 ~ +2 | 强烈反对 → 强烈支持 |
| 合法性 (Legitimacy) | 1-5 | 利益诉求的正当性 |
| 紧迫性 (Urgency) | 1-5 | 诉求的时间敏感度 |

**产出物**:
- `power_interest_matrix.csv` — 权力-利益评分矩阵
- `power_interest_plot.png` — 权力-利益四象限图
- `position_spectrum.png` — 立场光谱图
- `stakeholder_typology.md` — 利益相关方类型学分析

**Gate**: 🔄 Auto Advance

### S4: 互动网络与策略建议

**目标**: 构建利益相关方互动网络，制定政策推行策略

**网络分析**:
- 联盟关系 (Alliance)
- 对抗关系 (Opposition)
- 信息流 (Information Flow)
- 关键节点 (Gatekeepers / Bridges)

**策略矩阵**:

| 象限 | 利益相关方类型 | 策略 |
| ---- | -------------- | ---- |
| 高权力-高利益 | 关键参与者 | 深度参与、持续沟通 |
| 高权力-低利益 | 满意者 | 维持满意、定期知会 |
| 低权力-高利益 | 知情者 | 保持知情、赋能参与 |
| 低权力-低利益 | 观察者 | 最低限度监测 |

**产出物**:
- `interaction_network.json` — 互动网络 (节点 + 边 + 关系类型)
- `network_diagram.png` — 网络可视化图
- `engagement_strategy.md` — 利益相关方沟通/管理策略

**Gate**: ⛔ User Approval

### S5: 利益相关方分析报告

**目标**: 汇总为完整的利益相关方分析报告

**产出物**:
- `final_report.md` — 完整利益相关方分析报告
- `appendix/` — 档案 + 证据表 + 网络数据

**Gate**: 🔄 Auto Advance → User 最终审阅

---

## 3. 变量模板

```json
{
  "research_question": "{用户提供}",
  "policy_context": "{政策名称和背景}",
  "analysis_framework": "power_interest | mitchell_salience | network",
  "stakeholder_categories": ["{如: 政府/医疗机构/药企/患者/医保/学术界}"],
  "data_sources": ["{政策文件/公开报道/访谈/问卷}"],
  "geographic_scope": "{全国/省级/城市}",
  "time_scope": "{分析的时间范围}"
}
```
