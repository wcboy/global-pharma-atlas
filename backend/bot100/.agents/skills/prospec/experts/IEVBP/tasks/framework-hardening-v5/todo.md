# TODO — IEVBP Framework Hardening v5.0

> **执行顺序**: TF-04 → TF-01 → TF-03 → TF-02 → TF-05 → TF-06
> **Checklist 维护权**: E5 Supervisor 独占 — 主专家对话禁止自行打钩

---

## Phase 0: 前置准备 ✅

- [x] 确认所有 6 个非 VBP 省份文件已从 `data/cleaned/` 删除
- [x] 确认 neimenggu 标记为 REJECT-FUTURE, ningxia 标记为 REVIEW-KEEP
- [x] 确认当前 `pipeline.json` v4.0 和 `criteria.json` v4.1 内容完整
- [x] 创建 `scripts/` 目录下的框架级工具文件夹（如不存在）

## Phase 1: TF-04 — 标题过滤器 ✅

### Research

- [x] 汇总所有已知正确标题样本（≥10 个 ACCEPT 案例）
- [x] 汇总所有已知错误标题样本（≥6 个 REJECT 案例 + neimenggu 接续采购）
- [x] 归纳标题关键词模式（正向词/反向词/品种无关泛化）

### Implementation

- [x] 创建 `scripts/policy_title_filter.py`
  - [x] 实现 `TitleClassifier` 类，含 `classify(title: str) -> Literal["ACCEPT", "REJECT", "REVIEW"]`
  - [x] 正向关键词列表（集中带量采购 + 使用工作/落地执行/实施方案）
  - [x] 反向关键词列表（价格规范/治理/项目及价格/接续采购/公示名单）
  - [x] 品种关键词参数化（从 `project_config.json` 读取，不硬编码"口腔种植体"）
  - [x] REVIEW 分类触发条件（如混合型标题：同时含正向+反向词）
- [ ] 集成到 `qianfan_search_urls.py` — URL 发现后立即调用分类器
- [ ] 集成到 `auto_spider.py` — 爬取前验证标题分类结果

### Verification

- [x] 对现有 33 省份标题跑单元测试，ACCEPT/REJECT/REVIEW 分类结果与人工标注一致
  - **实际**: 20/20 self-test + 16/16 真实省份标题验证
- [x] 三次失败报告机制：同一省份连续 3 次 REJECT → 停止 + 输出告警

---

## Phase 2: TF-01 — 决策下沉 ✅

### Research

- [x] 盘点 E2_collector.md 中的所有自然语言决策逻辑（估计 8-12 处）
- [x] 标记哪些可以代码化（如 URL 优先级排序），哪些必须保留 LLM 判断

### Implementation

- [x] 创建 `scripts/decision_functions.py` — 集中存放所有决策函数
  - [x] `rank_urls(urls: list) -> list` — URL 质量排序
  - [x] `validate_md_content(filepath: str) -> bool` — 内容有效性验证
  - [x] `classify_gap_type(file_size, field_values) -> str` — Gap 类型分类
  - [x] `should_trigger_search_fallback(province_data) -> bool` — 搜索补全触发判断
  - [x] `calculate_truncation_threshold()` — 截断阈值计算
  - [x] `decide_url_fallback()` — URL 回退链状态机
  - [x] `should_trigger_e5_midcheck()` — E5 中检触发判断
  - [x] `check_deliverables()` — 交付物完整性检查
- [x] 更新 E2_collector.md — 每个决策点引用具体函数名而非自然语言描述

### Verification

- [x] 每个函数有 ≥3 个 doctest 用例 — **实际: 45/45 通过**
- [x] E2_collector.md 中不再存在自然语言决策描述 — **grep 验证 4/4 PASS**

---

## Phase 3: TF-03 — 模板/实例分离 ✅

### Research

- [x] 从 `pipeline.json` 中识别所有项目实例相关参数（如 llm_model, batch 分组等）
- [x] 从 `EXPERT.md` §5 的变量模板中提取项目配置 schema

### Implementation

- [x] 创建 `pipeline_template.json` — 纯框架逻辑（Stage 定义、Gate 类型、E5 hooks）
  - [x] 所有项目相关字段使用 `$ref:project_config#/...` 引用
- [ ] 创建 `project_config.schema.json` — 项目配置的 JSON Schema 定义
- [x] 创建 `projects/ievbp-dental-implant/project_config.json` — 口腔种植体实例
  - [x] 含 `procurement_item`, `intervention`, `regions`, `keywords`, `llm_config`, `scraping_config` 等
- [x] 创建 `scripts/instantiate_pipeline.py` — 从模板 + 配置生成完整的运行时 `pipeline.json`
- [ ] 更新 EXPERT.md §5 变量模板 — 引用新的 config schema

### Verification

- [x] 从模板 + 口腔种植体 config 重新生成的 `pipeline.json` 与当前版本语义等价
  - **实际**: 8/8 stages matched, batch_size=6, llm_model=deepseek-v3.2 全部正确解析
- [ ] 创建一个假的 `project_config.json`（如"冠脉支架"）验证模板可复用

---

## Phase 4: TF-02 — I/O Schema 契约 ✅

### Research

- [x] 盘点所有 Stage 的输入/输出文件及其当前格式
  - **实际**: 分析 S0(region_list.json), S3(*_extracted.json, extraction_schema.json), S4(data_profile_S4.json) 产出格式

### Implementation

- [x] 创建 `schemas/` 目录
  - [x] `schemas/region_list.schema.json` — E1→E2 的省份列表 (type: array, items: {en, zh}, uniqueItems)
  - [x] `schemas/policy_fields.schema.json` — E2→E4 的政策提取结果 (L1 核心字段 required, L2 可选, _metadata)
  - [x] `schemas/data_profile.schema.json` — E3→E5 的脱水报告 (build_timestamp, total_records, columns, null_report)
  - [x] `schemas/extraction_schema.schema.json` — S3 提取维度定义 (meta-schema: fields[].{name,type,level,required})
- [x] 创建 `scripts/validate_io.py` — 通用 Schema 验证器 (纯 Python, 零外部依赖)
  - [x] `validate(data_path, schema_path) -> ValidationResult`
  - [x] `validate_stage_deliverables(stage_id, project_dir, schemas_dir)` — 批量验证
  - [x] Stage 结束时自动调用，失败即阻断 (`on_fail: reject_stage_output`)
- [x] 更新 `pipeline_template.json` — S0/S3/S4 增加 `schema_gate` 字段 + 顶级 `io_contracts` 注册表

### Verification

- [x] validate_io.py self-test — **31/31 doctest 通过** (SchemaValidator + ValidationResult + validate)
- [x] 故意传入格式错误的 JSON (dict 传入 array schema) — 正确拒绝并报 type mismatch
- [x] instantiate_pipeline.py 兼容性 — **9/9 self-test 通过**，新增字段不破坏模板合并
- [x] pipeline_template.json JSON 语法验证 — 4 registry keys, 3/8 stages with schema_gate

---

## Phase 5: TF-05 — Checklist 遥控器 (E5 独占) ✅

### Research

- [x] 从各 E{1-4} md 文件中提取每个 Stage 的执行步骤序列

### Implementation

- [x] 为每个 Stage 创建 `checklists/checklist_{S0-S7}.json` (7 个文件)
- [x] 创建 `scripts/checklist_manager.py` — **91/91 doctest 通过**
  - [x] `tick(stage_id, step_id, evidence: str)` — E5 专属打钩函数
  - [x] `get_progress(stage_id) -> dict` — 读取当前进度
  - [x] `reset(stage_id)` — 重置 checklist 状态
  - [x] `assert_caller_is_e5()` — 调用者验证（硬性拒绝 E1-E4）
- [x] 更新 E5_supervisor.md — 增加 §7 Checklist Maintenance Protocol
- [x] 更新 E{1-4} md 文件 — 增加"禁止自行更新 checklist"约束 (`[v5.0]` 标记)

### Verification

- [x] E5 能正确加载 checklist 并逐项打钩 — CLI `tick S0 S0.1 "evidence"`
- [x] 主专家（E1-E4）调用 tick() 时被拒绝 — `assert_caller_is_e5()` raises PermissionError

---

## Phase 6: TF-06 — E5 检查脚本化

### Research

- [x] 将 criteria.json 中 E5-K1~K5/M1~M5 的每个检查项分解为可执行步骤

### Implementation

- [x] 创建 `scripts/e5_checks/` 目录
  - [x] `check_k1_anti_pattern.py` — 已知反模式复现检测 — **71/71 doctest 通过**
  - [x] `check_k2_advisory_compliance.py` — Pre-brief 遵循度 — **39/39 doctest 通过**
  - [x] `check_k3_param_compliance.py` — 参数合规性 — **47/47 doctest 通过**
  - [x] `check_k4_hallucination.py` — 幻觉模式检测 — **29/29 doctest 通过**
  - [x] `check_k5_search_trustworthiness.py` — 搜索补全可信度 — **37/37 doctest 通过**
  - [x] `check_m1_authority_consistency.py` — Province↔Authority 一致性 — **13/13 doctest 通过**
  - [x] `check_m2_file_size_anomaly.py` — 文件大小分布异常 — **35/35 doctest 通过**
  - [x] `check_m3_json_compliance.py` — JSON 解析合规 — **37/37 doctest 通过**
  - [x] `check_m4_guaranteed_sampling.py` — 极端离群值强制纳入 — **18/18 doctest 通过**
  - [x] `check_m5_post_completion_audit.py` — 搜索补全后审计 — **15/15 doctest 通过**
- [x] 创建 `scripts/e5_checks/run_all.py` — 一键执行全部检查 — **341/341 全局 selftest 通过**
- [x] 更新 E5_supervisor.md — 增加 §8 Automated Quality Gate Scripts
- [x] 更新 criteria.json → v4.2 — 每个检查项增加 `script` 字段

### Verification

- [ ] 对口腔种植体项目的现有 S3 输出运行全部检查脚本
- [ ] 验证 ERR-021/022 模式能被 check_k1 和 check_k4 脚本正确捕获

---

## Acceptance Criteria

### Must Have

- [x] `policy_title_filter.py` 能正确分类 ≥20 个标题样本，准确率 100%
- [x] `pipeline_template.json` + `project_config.json` 能生成与当前等价的运行时 pipeline
- [ ] 所有 Stage 的输入/输出有 JSON Schema 定义
- [x] E5 Checklist 机制中，非 E5 调用者被硬性拒绝 — **91/91 doctest, PermissionError 验证通过**
- [x] E5 的 10 个检查项均有对应的可执行脚本 — **341/341 doctest 通过**

### Nice to Have

- [ ] 创建一个假项目 config（如"冠脉支架集采"）验证框架通用性
- [ ] E5 检查脚本的汇总报告格式支持 Markdown 导出

### Out of Scope

- 运行任何实际爬虫任务
- 数据透视 UI 可视化
- Province Worker 并发调优
