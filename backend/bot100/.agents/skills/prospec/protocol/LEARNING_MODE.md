# Prospec Learning Mode Protocol (Apprentice Paradigm)

> **生效版本**: ProSpec v2.1
> 
> **模式定位**:
> - **Working Mode (工作模式)**: 默认执行模式。基于专家 (Expert) 已经沉淀的 Pipeline 和 Criteria 执行生产任务。
> - **Learning Mode (学习模式)**: 学徒校准模式。利用已完成的 Golden Master 项目作为靶点，让专家“逆向工程”推导并发明更优的方法论。

---

## 1. 触发方式与初始化

### 命令行触发
```bash
prospec calibrate --expert <EXPERT_NAME> --gm <PROJECT_NAME>
```

### 目录要求
学习模式要求目标专家的目录下存在金标准数据库结构：
```
experts/{EXPERT_NAME}/golden_masters/{PROJECT_NAME}/
├── raw/            # 原始脏数据及相关文档
└── golden/         # 完美处理好的回归面板数据、代码及打样报告
```

---

## 2. 学习模式核心准则 (Learning Criteria)

进入 Learning Mode 后，ProSpec 的部分核心校验规则发生改变，以鼓励专家自主发明和提取超越前人的规则逻辑。

### 准则一：超越性包容 (Inclusive Transcendence)

在标准的工作模式下，Evaluator 检查数据是否完全依照硬编码规范。在学习模式的双重 Diff 巡检下，**评估其数据结果的基准发生漂移：**
- **必须覆盖底线 (Base Requirement)**：Apprentice 产出的数据及处理逻辑，**必须至少**包含 Golden 原始数据处理过程中的所有信息（例如，原处理逻辑清洗掉的错误 INN，Apprentice 也必须有效应对）。
- **允许并鼓励超越 (Permitted Transcendence)**：允许 Apprentice 获取超越原有信息的覆盖度。如果 Apprentice 使用了更先进的插补算法（如KNN）、更好的正则表达式抢救了 Golden 处理逻辑中因偷懒而被 `dropna()` 强行抛弃的数据行——只要逻辑自洽且未引发严重的方差失真，Evaluator 应判定该行为为 **超越 (Exceed)** 并给予额外加权。

### 准则二：脱水限制放宽 (Relaxed Dehydration Constraint)

在常规的工作模式中，受限于 Context Window，大文件 CSV 强制应用 `dehydration_protocol` (脱水协议：即只传输 df.describe 和 metadata)。
在 **学习模式 (Learning Mode)** 中：
- `dehydration_protocol` 暂时被放宽甚至旁路屏蔽。
- 因为逆向比对 Diff (Deconstruction Phase) 需要纵览数据全貌以及极个别脏数据的行级别映射，系统允许 Generator 读取更大的数据切片，甚至允许其切分传输完整的错误比对日志以求深度学习并推导真正的清洗规则。

---

## 3. 校准三步曲 (The 3-Phase Loop)

### Phase 1: 逆向拆解 (Deconstruction)
Generator 大范围对齐 `raw` 和 `golden` 数据，推导出潜在的异常规则（例如，某种特殊采购名称怎么在 Golden 中被映射）。此时利用放宽后的全量数据视图。生成 **仮说清单 (Hypothesized Rules)**。

### Phase 2: 盲测复现 (Reconstruction)
Generator 被剥夺查看 `golden` 数据的权限，强制依据刚刚推导的仮说，对 `raw` 数据进行冷启动代码编写并清洗执行，从而产出 `apprentice_panel.csv`。

### Phase 3: 评审与固化 (Evaluation & Crystallization)
Evaluator 执行评估。若符合【超越性包容】的准则，即完成当前任务环节。
完成后，Generator 必须自动将其成功推导的规则、或用更优方法处理的技巧写入到专家的知识库中，实现能力进化。

**知识落库点：**
- `experts/{EXPERT_NAME}/knowledge/cleaning_playbook.md` (成功方法论)
- `experts/{EXPERT_NAME}/knowledge/failure_logs.json` (避坑经验)
