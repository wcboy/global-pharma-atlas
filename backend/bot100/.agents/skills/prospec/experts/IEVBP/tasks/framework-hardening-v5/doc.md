# IEVBP Framework Hardening v5.0 — Technical Document

## Summary

从 v4.1 "Expert Council 混合执行" 升级到 v5.0 "弱模型可复现 (Weak-Model Reproducible)" 架构。核心变化是将框架从"叙述驱动 (Narrative-Driven)"重构为"代码驱动 (Code-Driven)"——关键决策逻辑下沉为 Python 函数，Stage 间交互通过 JSON Schema 硬约束，E5 的质量检查由自然语言审查升级为脚本化审计。

## Key Decisions

### Decision 1: 标题过滤器 — 三级分类 vs 二级分类

- **Options considered**:
  - A) 二级分类 (ACCEPT / REJECT) — 简单直接
  - B) 三级分类 (ACCEPT / REJECT / REVIEW) — 增加灰色地带处理
  - C) LLM 辅助分类 — 用 LLM 判断标题相关性
- **Chosen**: B) 三级分类
- **Rationale**: 二级分类会丢失 ningxia 这类混合型文件；LLM 辅助分类违背"降低模型依赖"的核心目标。三级分类用纯关键词匹配（代码确定性），REVIEW 类交给人工或 E5 二次判断——在准确率和自动化之间找到最佳平衡。

### Decision 2: 项目配置格式 — JSON vs YAML

- **Options considered**:
  - A) YAML — 人类可读性更好，注释友好
  - B) JSON — 程序解析一致性更高，json.loads() 原生支持
- **Chosen**: B) JSON
- **Rationale**: 用户明确要求。IEVBP 管道中所有中间产物均为 JSON，保持格式统一减少项目中格式转换的心智负担。配置注释需求通过 `_comment` 字段实现。

### Decision 3: Checklist 维护权 — E5 独占 vs 共享

- **Options considered**:
  - A) 共享维护 — E1-E4 自行打钩，E5 审核
  - B) E5 独占维护 — 只有 E5 能修改 checklist status
  - C) 自动维护 — 代码检测到产出物后自动打钩
- **Chosen**: B) E5 独占维护
- **Rationale**: 用户明确要求。核心逻辑：执行者不应同时是验证者。自行打钩的模式在弱模型上会导致"跳步"（做完 S1.1 直接勾 S1.1→S1.5）。E5 作为独立裁变实例，通过检查产出物证据来决定是否打钩。

### Decision 4: 决策下沉的粒度 — 全代码化 vs 混合

- **Options considered**:
  - A) 彻底代码化 — 所有决策逻辑都写成 Python 函数
  - B) 混合模式 — 可确定性判断的代码化，需要语义理解的保留 LLM
- **Chosen**: B) 混合模式
- **Rationale**: 有些决策本质上需要语义理解（如"这段文本是否是转发通知？"、"这个表格结构是否合理？"），强行代码化会导致脆弱的 heuristic。原则：**凡是能写成 `if/else/regex` 的，必须代码化；凡是需要 NLU 的，保留 LLM 但配上 structured output schema**。

### Decision 5: 模板实例化机制 — 构建时 vs 运行时

- **Options considered**:
  - A) 构建时实例化 — `instantiate_pipeline.py` 生成完整的 `pipeline.json` 后再运行
  - B) 运行时合并 — Agent 读取模板 + config 在内存中合并
- **Chosen**: A) 构建时实例化
- **Rationale**: 运行时合并要求 Agent 理解 `$ref` 解析逻辑——弱模型做不到。构建时生成一个完整的、自包含的 `pipeline.json`，Agent 只需读取一个文件即可，零认知负担。

### Decision 6: 政策类型分类体系 — 扩展为四类

- **原三类**: 集采执行 / 价格规范 / 其他
- **新四类**:

| 类型 ID | 名称 | 匹配模式 | 处置 |
|---------|------|----------|------|
| `VBP_IMPL` | 集采落地执行 | 集中带量采购 + (使用工作\|落地\|实施方案) | ACCEPT |
| `PRICE_REG` | 价格规范/治理 | (规范\|治理) + (价格\|服务项目) 且不含"集中带量采购" | REJECT |
| `VBP_CONT` | 接续采购 | 接续(采购\|集采) | REJECT-FUTURE |
| `HYBRID` | 混合型 | 同时含 VBP_IMPL 正向词 + PRICE_REG 反向词 | REVIEW |

## Technical Details

### Architecture: 新增文件布局

```
.agents/skills/prospec/experts/IEVBP/
├── EXPERT.md                    # ← v5.0 更新: 引用模板/实例分离
├── pipeline_template.json       # [NEW] 框架模板 (品种无关)
├── project_config.schema.json   # [NEW] 项目配置 JSON Schema
├── criteria.json                # ← v5.0 更新: 增加 script 字段
├── pipeline.json                # ← 由 instantiate_pipeline.py 生成
├── council/
│   ├── E{1-4}_*.md              # ← v5.0 更新: 引用决策函数
│   └── E5_supervisor.md         # ← v5.0 更新: Checklist 维护协议
├── knowledge/
│   └── (不变)
├── schemas/                     # [NEW] I/O 契约目录
│   ├── region_list.schema.json
│   ├── policy_fields.schema.json
│   ├── data_profile.schema.json
│   └── extraction_schema.schema.json
├── scripts/
│   ├── policy_title_filter.py   # [NEW] 三级标题分类器
│   ├── decision_functions.py    # [NEW] 决策下沉函数集合
│   ├── validate_io.py           # [NEW] Schema 验证器
│   ├── instantiate_pipeline.py  # [NEW] 模板 → 运行时 pipeline 生成器
│   ├── checklist_manager.py     # [NEW] E5 独占 Checklist 管理器
│   └── e5_checks/               # [NEW] E5 脚本化检查目录
│       ├── check_k1_anti_pattern.py
│       ├── check_k2_advisory_compliance.py
│       ├── check_k3_param_compliance.py
│       ├── check_k4_hallucination.py
│       ├── check_k5_search_trustworthiness.py
│       ├── check_m1_authority_consistency.py
│       ├── check_m2_file_size_anomaly.py
│       ├── check_m3_json_compliance.py
│       ├── check_m4_guaranteed_sampling.py
│       ├── check_m5_post_completion_audit.py
│       └── run_all.py
├── checklists/                  # [NEW] Stage 执行清单 (E5 独占维护)
│   ├── checklist_S0.json
│   ├── checklist_S1.json
│   ├── checklist_S2.json
│   ├── checklist_S3.json
│   ├── checklist_S4.json
│   ├── checklist_S5.json
│   ├── checklist_S6.json
│   └── checklist_S7.json
└── tasks/
    └── framework-hardening-v5/  # 本任务
        ├── README.md
        ├── todo.md
        ├── doc.md (本文件)
        └── log.md
```

### 数据流: 模板实例化

```
                 project_config.json
                    (品种+省份+参数)
                         │
                         ▼
  pipeline_template.json ──▶ instantiate_pipeline.py ──▶ pipeline.json (运行时)
  (框架骨架)                                               (完整+自包含)
```

### E5 Checklist 维护协议

```
  E1/E2/E3/E4 执行任务
        │
        ▼ 产出 deliverable 文件
        │
  ┌─────▼─────────────────────┐
  │ E5 Supervisor (独立实例)    │
  │  1. 检查 deliverable 存在性 │
  │  2. 运行对应 check_*.py     │
  │  3. 通过 → tick(stage, step)│
  │  4. 失败 → FAIL + 不打钩    │
  └───────────────────────────┘

  ⛔ E1-E4 调用 tick() → AssertionError("Only E5 can update checklist")
```

### policy_title_filter.py 核心接口

```python
class TitleClassifier:
    """政策标题三级分类器。品种关键词从 project_config.json 加载。"""

    def __init__(self, config_path: str):
        """从 project_config.json 加载品种关键词和分类规则。"""
        ...

    def classify(self, title: str) -> dict:
        """
        Args:
            title: 政策文件标题（如"XX省关于做好口腔种植体系统省际联盟集中带量采购..."）

        Returns:
            {
                "verdict": "ACCEPT" | "REJECT" | "REVIEW",
                "policy_type": "VBP_IMPL" | "PRICE_REG" | "VBP_CONT" | "HYBRID" | "UNKNOWN",
                "matched_keywords": ["集中带量采购", "使用工作"],
                "rejected_keywords": [],
                "confidence": 0.95,
                "reason": "标题同时包含正向关键词'集中带量采购'和'使用工作'，分类为集采落地执行。"
            }
        """
        ...

    def batch_classify(self, titles: list[str]) -> list[dict]:
        """批量分类。"""
        return [self.classify(t) for t in titles]
```

## Open Questions

- [x] 项目配置格式 → JSON (用户确认 2026-04-09)
- [x] Checklist 维护权 → E5 独占 (用户确认 2026-04-09)
- [x] neimenggu 接续采购分类 → REJECT-FUTURE (用户确认 2026-04-09)
- [ ] `assert_caller_is_e5()` 的实现方式：通过函数参数传递 caller_id（简单但可伪造）还是通过环境变量/文件锁（更强但更复杂）？→ 建议：先用参数传递 + E5 prompt 中硬编码 caller token，v6.0 再升级
