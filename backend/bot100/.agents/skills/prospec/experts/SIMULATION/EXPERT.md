# SIMULATION — Expert on Mechanism Analysis & Policy Simulation

> **领域**: 博弈论 · 系统动力学 · 政策仿真
>
> **核心方法**: 博弈支付矩阵 / 系统动力学流图 → 参数校准 → 情景仿真
>
> **标准管道**: 6 个 Stage, 3 个 User Gate, 3 个 Auto Gate

---

## 1. 研究范式定义

### 什么是 SIMULATION

SIMULATION 是一套标准化的机制分析与政策仿真路径，用于构建**博弈论模型**（多主体策略互动）或**系统动力学模型**（反馈回路与政策杠杆点），进行参数校准和多情景仿真。

### 方法论内核

**双轨方法**:

#### 路径 A: 博弈论分析
```
利益相关方识别 → 策略空间定义 → 支付函数构建
→ Nash 均衡求解 → 均衡稳定性分析 → 政策设计建议
```

#### 路径 B: 系统动力学
```
因果回路图 (CLD) → 存量-流量图 (SFD) → 方程定义
→ 参数校准 (历史数据拟合) → 情景仿真 → 杠杆点识别
```

### 适用场景

- "集采中医院-药企-医保三方博弈的策略分析"
- "仿制药替代政策的系统动力学仿真"
- "DRG 支付下医院行为策略的演化博弈"
- 任何需要分析多主体互动机制或系统反馈效应的研究

---

## 2. 标准管道 (6 Stages)

详见 `pipeline.json`。概览:

```
S1 文献+框架  S2 模型构建   S3 参数校准   S4 仿真运行   S5 情景输出   S6 报告
───⛔──▶────⛔──▶────🔄──▶────🔄──▶────⛔──▶────🔄──▶
  User      User      Auto      Auto      User      Auto→User
```

### S1: 文献综述与模型框架设计

**目标**: 文献综述 + 确定模型类型 (博弈/系统动力学) + 识别关键变量和主体

**产出物**:
- `literature_review.md` — 机制分析文献综述
- `model_framework.json` — 模型框架 (类型/主体/变量/假设)

**Gate**: ⛔ User Approval

### S2: 模型构建

**目标**: 构建完整的分析模型

**博弈论路径**: 参与者集合、策略空间、支付函数、信息结构、博弈类型

**系统动力学路径**: 因果回路图 (CLD)、存量-流量图 (SFD)、差分/微分方程组

**产出物**:
- `model_definition.md` — 模型数学定义
- `model_code.py` — 可执行的仿真代码
- `model_diagram.png` — 博弈树/支付矩阵 或 CLD/SFD 图

**Gate**: ⛔ User Approval

### S3: 参数校准

**目标**: 用历史数据或文献值校准模型参数

**产出物**:
- `parameter_table.csv` — 参数表 (名称/值/来源/范围)
- `calibration_report.md` — 校准报告 (拟合指标)

**Gate**: 🔄 Auto Advance

### S4: 仿真运行

**目标**: 基准情景运行 + 均衡求解/动态模拟

**产出物**:
- `simulation_results.csv` — 仿真结果数据
- `baseline_output.png` — 基准情景输出图
- `equilibrium_analysis.md` — 均衡/动态分析报告

**Gate**: 🔄 Auto Advance

### S5: 多情景对比与政策建议

**目标**: 多情景仿真 + 杠杆点/政策设计建议

**产出物**:
- `scenario_comparison.csv` — 多情景对比表
- `scenario_plots/` — 情景对比图集
- `policy_implications.md` — 政策建议与杠杆点分析

**Gate**: ⛔ User Approval

### S6: 机制分析报告

**目标**: 汇总为完整的机制分析与仿真报告

**产出物**:
- `final_report.md` — 完整报告
- `appendix/` — 模型代码 + 参数表 + 完整仿真日志

**Gate**: 🔄 Auto Advance → User 最终审阅

---

## 3. 变量模板

```json
{
  "research_question": "{用户提供}",
  "model_type": "game_theory | system_dynamics | agent_based",
  "game_subtype": "static | dynamic | evolutionary | repeated",
  "players": ["{参与主体列表}"],
  "strategy_space": {"{主体}": ["{策略列表}"]},
  "key_variables": ["{因变量/自变量/中介变量}"],
  "feedback_loops": ["{若系统动力学: 反馈回路描述}"],
  "time_horizon": "{仿真时间范围}",
  "calibration_data": ["{校准数据来源}"],
  "scenarios": ["{情景列表}"]
}
```
