# Development Log

## 2026-04-09

### Done
- Nano-spec 创建完成 (README.md, todo.md, doc.md, log.md)
- ERR-022 数据清洗: 删除 6 个非 VBP 省份 (fujian, gansu, yunnan, guangxi, chongqing, shanghai)
- LEARNINGS.md 分类更新: neimenggu → REJECT-FUTURE, ningxia → REVIEW-KEEP
- web_ui.py 本地化修复 (API handler 默认参数 → 中文)
- pivot_ui.html Ranking tab 默认值修复
- doc.md 技术方案定稿: 6 项核心决策 + 文件布局 + 接口设计
- **[TF-04 COMPLETE]** `policy_title_filter.py` 实现并验证
  - TitleClassifier: 7 层优先级瀑布分类（VBP_IMPL / PRICE_REG / VBP_CONT / HYBRID / PUBLIC_LIST / OFF_TOPIC）
  - Self-test: 20/20 通过，涵盖 ACCEPT×10 / REJECT×6 / REVIEW×4
  - 实际数据验证: 16 省份标题全部分类正确（ACCEPT=11, REJECT=1, REVIEW=4）
  - 关键修复: 宁夏 HYBRID 误判（增加独立 `专项治理` pattern）、河北纯 REJECT 误判（增加 Case 7e HYBRID 分支）
  - 架构: 品种关键词从 `project_config.json` 加载，框架品种无关

- **[TF-01 COMPLETE]** `decision_functions.py` 实现并验证
  - 8 个函数: rank_urls, validate_md_content, classify_gap_type, should_trigger_search_fallback, calculate_truncation_threshold, decide_url_fallback, should_trigger_e5_midcheck, check_deliverables
  - Self-test: 45/45 通过
  - E2_collector.md 更新: 6 处自然语言决策描述全部替换为函数引用
  - 验证: grep 确认 E2 中不再存在自然语言决策模式 (4/4 PASS)

- **[TF-03 COMPLETE]** 模板/实例分离
  - `pipeline_template.json`: 框架级模板，项目字段全部 `$ref:project_config#/` 引用
  - `projects/ievbp-dental-implant/project_config.json`: 口腔种植体实例配置
  - `scripts/instantiate_pipeline.py`: Build-time 合成脚本 (9/9 doctest + 8/8 stage match)
  - 集成验证: template + dental-implant config → pipeline.json 语义等价
  - 关键修复: version 字段伪 $ref 去除 (纯 stamp)

- **[TF-02 COMPLETE]** JSON Schema I/O 契约
  - `schemas/`: 4 个 JSON Schema (region_list, policy_fields, data_profile, extraction_schema)
  - `scripts/validate_io.py`: 纯 Python Schema 验证器 (31/31 doctest, 零外部依赖)
  - `pipeline_template.json`: 新增 `io_contracts` 注册表 + S0/S3/S4 `schema_gate` blocking 关卡
  - 验证: 正确/错误 JSON 均正确处理; instantiate_pipeline 兼容性 9/9 通过

- **[TF-05 COMPLETE]** Checklist 遥控器 (E5 独占)
  - `checklists/checklist_{S0-S7}.json`: 7 个 Stage 的细粒度执行步骤 checklist
  - `scripts/checklist_manager.py`: E5 专属控制器 (91/91 doctest, tick/reset/report CLI)
  - `assert_caller_is_e5()`: 硬性权限边界 — PermissionError 拦截非 E5 调用
  - E5_supervisor.md §7: Checklist Maintenance Protocol 集成
  - E{1-4} 文件: 全部标注 `[v5.0] 禁止自行修改 checklist` 约束

### In Progress
- Phase 6 (TF-06): E5 检查脚本化

### Blocked
- None

### Notes
- 用户明确要求：**优化框架设计 > 跑通具体项目**。所有代码实现以框架通用性为首要目标。
- LLM 调用仅保留在语义理解类决策中；所有可确定性逻辑必须代码化。
- 接续采购 (VBP_CONT) 确认为独立政策类型，不纳入第一轮集采执行，但保留为 REJECT-FUTURE 而非直接删除。
- E5 Checklist 维护权为硬约束：执行者禁止自行打钩。
