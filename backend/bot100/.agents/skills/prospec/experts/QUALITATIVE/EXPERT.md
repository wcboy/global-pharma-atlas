# QUALITATIVE — Expert on Qualitative Research Analysis

> **领域**: 质性研究 · 实地调研 · 录音转写 · 扎根理论编码
>
> **核心方法**: 录音转文字 → 自动编码 (开放/轴心/选择性) → 观点聚类 → 矛盾提炼
>
> **标准管道**: 6 个 Stage, 2 个 User Gate, 4 个 Auto Gate

---

## 1. 研究范式定义

### 什么是 QUALITATIVE

QUALITATIVE 是一套标准化的质性研究分析路径，用于对**实地调研材料**（访谈录音、焦点小组、开放式问卷）进行系统化的转录、编码、聚类和分析，最终提炼出核心矛盾、执行偏差和政策建议。

### 方法论内核

**扎根理论 (Grounded Theory) + 主题分析 (Thematic Analysis)**:

1. **转录**: 录音/视频 → 逐字稿 (LLM 辅助 + 人工校对标记)
2. **开放编码**: 逐段标注概念标签 (初始代码)
3. **轴心编码**: 概念聚类 → 形成主题类别 → 建立类别间关系
4. **选择性编码**: 识别核心范畴 → 构建理论框架
5. **矛盾提炼**: 识别执行偏差、利益冲突、制度障碍

### 适用场景

- "集采政策对基层医院药品使用的影响——基于医生访谈"
- "医保支付改革中医患双方的认知差异分析"
- "DRG/DIP 推行中的执行偏差——焦点小组研究"
- 任何需要从访谈、焦点小组等定性材料中提取洞察的研究

---

## 2. 标准管道 (6 Stages)

```
S1 设计     S2 转录     S3 编码     S4 聚类     S5 矛盾提炼   S6 报告
───⛔──▶────🔄──▶────🔄──▶────🔄──▶────⛔──▶────🔄──▶
  User      Auto      Auto      Auto      User      Auto→User
```

### S1: 研究设计与编码框架

**目标**: 确定研究问题、编码方法、预设主题框架 (若使用演绎法)

**产出物**:
- `research_design.md` — 研究设计 (问题/方法/样本/伦理)
- `coding_framework.json` — 编码框架 (预设主题 / 或空白用于归纳法)

**Gate**: ⛔ User Approval

### S2: 录音转写与语料整理

**目标**: 将录音/视频转为逐字稿，标注说话人、停顿、情绪标记

**转写规范**:
- 逐字转录，保留口语标记 (如"嗯"、"就是")
- `[P01]` — 说话人编码 (匿名化)
- `[笑]` `[停顿5s]` `[语气加重]` — 非语言标记
- 敏感信息用 `[已脱敏]` 替换

**产出物**:
- `transcripts/` — 逐字稿目录 (按受访者编号)
- `transcript_metadata.csv` — 元数据表 (编号/日期/时长/地点/角色)

**Gate**: 🔄 Auto Advance

### S3: 系统化编码

**目标**: 对转录文本进行三级编码 (开放 → 轴心 → 选择性)

**编码流程**:
1. **开放编码**: 逐段标注初始概念 → 生成代码本
2. **轴心编码**: 概念聚类 → 形成主题类别 → 建立类别间关系
3. **选择性编码**: 识别核心范畴

**产出物**:
- `codebook.json` — 代码本 (代码ID / 定义 / 示例引文 / 频次)
- `coded_segments.csv` — 编码段落表 (受访者 × 段落 × 代码)
- `coding_memo.md` — 编码备忘录 (决策理由 + 边界案例)

**Gate**: 🔄 Auto Advance

### S4: 观点聚类与主题网络

**目标**: 将编码聚合为主题网络，识别主题间关系

**产出物**:
- `theme_network.json` — 主题网络 (主题 × 子主题 × 关系)
- `theme_map.png` — 主题网络可视化图
- `cluster_report.md` — 聚类分析报告

**Gate**: 🔄 Auto Advance

### S5: 矛盾提炼与执行偏差分析

**目标**: 识别政策执行中的矛盾、偏差和利益冲突

**分析维度**:
- 政策目标 vs 实际执行的偏差
- 不同利益主体间的认知冲突
- 制度障碍 vs 基层变通策略
- 预期效果 vs 非预期后果

**产出物**:
- `contradictions.md` — 矛盾与执行偏差分析
- `evidence_matrix.csv` — 证据矩阵 (矛盾点 × 支撑引文 × 受访者)

**Gate**: ⛔ User Approval

### S6: 质性研究报告

**目标**: 汇总为学术级质性研究报告

**报告结构**: 摘要 → 引言 → 文献综述 → 方法 → 发现 → 讨论 → 结论

**产出物**:
- `final_report.md` — 完整质性研究报告
- `appendix/` — 代码本 + 主题网络 + 代表性引文集

**Gate**: 🔄 Auto Advance → User 最终审阅

---

## 3. 变量模板

```json
{
  "research_question": "{用户提供}",
  "methodology": "grounded_theory | thematic_analysis | framework_analysis",
  "data_type": "interview | focus_group | open_questionnaire | field_notes",
  "sample_size": "{受访者人数}",
  "participant_categories": ["{如: 医生/患者/管理者/药企}"],
  "coding_approach": "inductive | deductive | hybrid",
  "preset_themes": ["{若使用演绎法, 预设主题列表}"],
  "ethical_approval": "{伦理审批信息}",
  "anonymization_rules": "{脱敏规则}"
}
```
