# IEVBP Errors Registry

> Auto-maintained by E5 Supervisor. Each entry is a confirmed error pattern that must be checked against in future runs.
> Format: ERR-{NNN} | Stage | Anti-pattern | Detection Method

---

## ERR-001: 空文件 / 404 错误页面未被拦截 (S1)
**Anti-pattern**: 爬取阶段将 HTTP 404/错误页面保存为 `.md` 文件，后续阶段误认为有效内容。
**Detection**: `file_size < 200 bytes` OR `first_line` 匹配 POISON_WORDS `['404', 'not found', '找不到', '已撤稿', '已删除', '页面不存在']`
**Prevention**: `validate_md_content()` 函数在 `load_province_text()` 前过滤。

## ERR-002: HTML Table 数据丢失 (S2)
**Anti-pattern**: 清洗脚本直接 strip `<table>` 标签，丢失价格分级表等关键数据。
**Detection**: 清洗前后字节比 `cleaned_size / raw_size < 0.5` 且原文含 `<table>`。
**Prevention**: 强制 HTML → Markdown pipe-table 转换。
**Reference**: F003, LRN-004

## ERR-003: Python str.format() 与 JSON 模板冲突 (S3)
**Anti-pattern**: Prompt 含 `{"field": "value"}` JSON 示例时使用 `.format()` 或 f-string，触发 `KeyError`。
**Detection**: 代码审查中检查 prompt 变量是否使用 `.format()` / `f"..."` 且包含花括号。
**Prevention**: 使用 `__PLACEHOLDER__` + `.replace()`。
**Reference**: F006, LRN-007

## ERR-004: LLM Provider 地区封锁 (S3)
**Anti-pattern**: 依赖单一 LLM provider，在地区限制 (403) 或 API key 配置问题下导致全批失败。
**Detection**: 连续 2 次 API 调用返回非 200 状态码。
**Prevention**: Provider 降级链至少 2 层。当前: ModelArts MaaS (primary) → Lemon API (fallback)。
**Reference**: F004

## ERR-005: 文件大小阈值过低漏检 (S1/E5)
**Anti-pattern**: 原 `< 100 bytes` 阈值无法捕获超短转发通知 (辽宁 1051B)，导致 E5 mid-check 漏检。
**Detection**: E5-M2 现使用双阈值: `< 200B` → CRITICAL, `< 2000B` → WARN。
**Prevention**: 升级后的 `e5_midcheck.py` 已修复。
**Reference**: F015, LRN-010

## ERR-006: 截断阈值硬编码 (S3)
**Anti-pattern**: 截断阈值使用固定经验值 (12000 chars)，未基于实际文件大小分布。
**Detection**: 观察截断日志中 `[... 文档已截断 ...]` 出现次数。
**Prevention**: `阈值 = max(all_file_sizes) * 1.3`，动态计算。
**Reference**: F010, LRN-008

## ERR-007: 路径层级数错 (Infra)
**Anti-pattern**: 连续 `os.path.dirname()` 层级计数错误，导致文件路径定位到错误目录。
**Detection**: 脚本启动时打印 `resolved_path` 并检查目录是否存在。
**Prevention**: 使用 `pathlib.Path(__file__).parents[N]` 并注释每层含义。
**Reference**: F013, LRN-012

## ERR-008: Electron Sandbox 外置盘写入 (Infra)
**Anti-pattern**: 在 Antigravity/Cursor IDE 内直接 `python3` 写入 `/Volumes/` 路径，抛出 `PermissionError: [Errno 1]`。
**Detection**: 写入操作返回 exit code 1 且错误信息含 "Operation not permitted"。
**Prevention**: 所有外置盘写入通过 `sysexec` 执行。
**Reference**: F014, LRN-011

## ERR-009: 跨省 issuing_authority 幻觉 (S3)
**Anti-pattern**: LLM 将省份 A 的政策文档的 `issuing_authority` 错误填充为省份 B 的机构名称。
**Detection**: `province_zh not in issuing_authority AND any(other_province in issuing_authority)`。
**Prevention**: `validate_province_authority()` 后处理函数 + E5-M1 抽检。
**Reference**: F005

## ERR-010: E5 随机抽样逃逸 (E5)
**Anti-pattern**: 极端离群值 (L2=0, file_size<2KB) 在纯随机抽样中有概率不被选中，导致全批 PASS。
**Detection**: E5-M4 guaranteed sampling 逻辑缺失。
**Prevention**: `L2_hits == 0` 的省份强制纳入 E5-M4 抽样池。
**Reference**: F015, LRN-010

## ERR-011: Search 补全结果未经 Golden Master 验证 (S3.5)
**Timestamp**: 2026-04-08
**Anti-pattern**: 搜索增强补全直接将 LLM 返回的内容合入最终数据，未与已有提取结果交叉验证，可能引入跨省数据或过期信息。
**Detection**: 补全字段缺少 `confidence` 标签或 `source_type` 标记。
**Prevention**: 双验证范式 (Golden Master + Authority Check)，仅 `high/low` confidence 自动合入，`conflict` 隔离人工审阅。
**Reference**: LRN-013

## ERR-012: source_gap 误判为 extraction_failure (S3/E5)
**Timestamp**: 2026-04-08
**Anti-pattern**: 将 `file_size < 2KB` 的转发/公告类文件的空字段计入 LLM 提取失败率，误导覆盖率评估和 Search Completer 的优先级排序。
**Detection**: 检查 `file_size_bytes` 字段，低于 2KB 的省份其空字段应归类为 `source_gap` 而非 `extraction_failure`。
**Prevention**: Gap Detection 阶段按 `file_size` 分类空字段原因：`source_gap` (文档不含此信息) vs `extraction_gap` (文档可能含但 LLM 漏提) vs `search_candidate` (可通过搜索补全)。
**Reference**: F011, LRN-009

## ERR-013: Gap 分类优先级错误 (S3.5)
**Timestamp**: 2026-04-08
**Anti-pattern**: `search_candidate` 判定逻辑先于 `source_gap` 检查执行，导致 `file_size < 2KB` 的省份被错误分类为 `search_candidate` 而非 `source_gap`，浪费搜索 API 配额且可能拉到地市级非权威数据。
**Detection**: 验证 `classify_gap()` 函数中 `file_size < SOURCE_GAP_THRESHOLD` 判定是否在 `SEARCH_PRIORITY_FIELDS` 检查之前。
**Prevention**: `source_gap` 判定始终优先于所有其他分类。`search_completer.py` 中已强制此顺序。
**Reference**: ERR-012, LRN-009

## ERR-014: Search Prompt 字段描述与 JSON 输出模板冲突 (S3.5)
**Timestamp**: 2026-04-08
**Anti-pattern**: 搜索 prompt 中同时使用了 `__PLACEHOLDER__` 占位符和 JSON 输出格式示例中的 `{"field1": ""}`，但未统一处理策略，导致部分 f-string 路径仍可能触发 `KeyError`。
**Detection**: 审查 `SEARCH_USER_TEMPLATE` 中所有 `{` 和 `}` 的使用场景。
**Prevention**: Search prompt 中的 JSON 示例使用**原始字符串**（不经过任何 format/replace 处理），所有动态内容仅通过 `__PLACEHOLDER__` + `.replace()` 注入。已在 `search_completer.py` 中统一实施。
**Reference**: ERR-003, LRN-007

## ERR-015: 增量补全覆盖已有结果 — Merge Base 侵蚀 (S3.5)
**Timestamp**: 2026-04-08
**Anti-pattern**: `search_completer.py` Stage 4 merge 始终从 `policy_fields.json`（原始文件）加载数据，忽略已存在的 `policy_fields_completed.json`。当 `--province hebei` 单独运行时，merge 重写 completed 文件，覆盖了之前的搜索增强结果（北京/天津/内蒙古/辽宁等 10 个已填字段被清空）。
**Detection**: 增量运行后对比 completed 文件行数/字段数是否减少。
**Prevention**: Stage 4 merge 优先使用 `COMPLETED_PATH` 作为 base（如果存在），fallback 到原始文件。已在 `search_completer.py` 中修复。
**Reference**: LRN-016

## ERR-016: Pro 模型 API Timeout 导致搜索静默失败 (S3.5)
**Timestamp**: 2026-04-08
**Anti-pattern**: `gemini-2.5-pro-search` 的推理链比 Flash 长 2-3 倍，120s 默认 timeout 不足，首次请求超时后脚本直接放弃该省份（无重试）。山西省的 0/2 → 2/2 改善完全来自于延长 timeout 和添加重试。
**Detection**: 搜索日志出现 `The read operation timed out` 且该省 Found=0/N。
**Prevention**: Pro 模型的 `api_timeout` 提升至 300s，添加 `max_retries=2` 重试逻辑，重试间隔使用递增 backoff。
**Reference**: ERR-015

---

# IEVBP v4.2 防御规则 (Upgrade Defensive Rules)

以下 7 条防御规则源自 2026-04-22 statin 复刻后的 Golden Master 对比, 对应 v4.2 的 P1-P7 升级。每条 ERR 在编译时由 E5 监控并在检测到复现时 FAIL。

## ERR-023: source_class 全时回溯打标 (S4, v4.2 P1)
**Timestamp**: 2026-04-22
**Anti-pattern**: `CASE WHEN 企业='过评' AND (试点='中选' OR 扩围='中选') THEN '中选仿制'` — 这是 v4.1 复刻的元凶。把扩围 (2019-09 生效) 中选企业在 t<21 窗口也标为"中选仿制", 造成"标签已置但未放量"的低采购量被误读为负跳变 β₂。
**Detection**:
  1. E5 post-review 检查 S4 打标脚本, grep `试点中选|扩围中选` 的 `OR` 联结;
  2. 检查是否调用 `scripts/policy_timeline.py:PolicyTimeline.classify()`; 若未调用 → FAIL.
**Prevention**: 必须使用 `PolicyTimeline.classify(firm, year_month, generic_name, enterprise_nature)` 按月动态分类. 参见 `council/E3_data_architect.md §5.3`.
**Evidence**: 瑞舒中选仿制 DDDs β₂ 论文 +347.87 vs v4.1 复刻 -145.29 (符号翻转, 差距 138%)
**Reference**: LRN-028, PTRN-002, golden_master_comparison.md §2.3

## ERR-024: 在 staggered 政策上套用单干预点 ITS (S5, v4.2 P2)
**Timestamp**: 2026-04-22
**Anti-pattern**: `policy_events.json` 中存在 ≥2 个 `effective_date`, 但 harness 仅声明单一 `intervention_date`, 且未声明 `single_intervention_justification`。
**Detection**: E5-K6 `check_k6_temporal_validity.py` 产出 verdict=BLOCKED; 或 `PTRN-001/002/COV` 触发 CRITICAL finding.
**Prevention**: `pipeline.json S5.intervention_points[]` 必须为数组; 单干预降级需 (1) 明确 justification, (2) policy_events.json 中所有 effective_date 必须被覆盖 OR 解释为什么可以忽略某些。
**Reference**: LRN-029, PTRN-001..004

## ERR-025: E5 只验证集合完整性而不审查时序语义 (E5, v4.2 P3)
**Timestamp**: 2026-04-22
**Anti-pattern**: E5 post-review 仅通过"规则在 N 行 100% 入类"就 PASS, 未检查时序语义。例如 v4.1 的 E5 在 statin S0 post-review 评 92/100, 但完全未识别瑞舒 4+7 未中选这一 PTRN-002 情形。
**Detection**: `criteria.json E5_supervisor_dimensions.checks` 是否包含 `id=E5-K6`; E5 eval 是否引用 policy_patterns.md; 未引用 → FAIL.
**Prevention**:
  1. `council/E5_supervisor.md §2` 的 knowledge_injection 必须包含 `policy_patterns.md` + `policy_facts/`;
  2. S3.5 与 S5 的 post_review 必须跑 K6 脚本。
**Reference**: LRN-030

## ERR-026: HAC 显著性翻转选择性披露 (S7, v4.2 P4)
**Timestamp**: 2026-04-22
**Anti-pattern**: `final_report.md` 仅讨论 `newly_significant` (有利翻转, 如瑞舒原研 DDDs OLS 0.111→HAC 0.027) 而未讨论 `lost_significance` (不利翻转, 如瑞舒合并 DDDs OLS 0.024→HAC 0.140 失显)。
**Detection**: `scripts/robustness_symmetry_check.py` 产出 `hac_flip_summary.json`; S7 Evaluator 调用 `check_report_discloses()` 检查每条 `lost_significance` 的 series_id 是否在 report 中出现且附近含披露关键词。
**Prevention**:
  1. S5 产出 `regression_results.csv` + `regression_results_hac.csv` + `hac_flip_summary.json`;
  2. S7 `final_report §4` 必须含"稳健性翻转完整清单"小节, 对 `lost_significance` 逐条讨论。
**Reference**: LRN-031, criteria.json S7-C4, pipeline.json.stages[S7].hac_disclosure_gate

## ERR-027: 假设库仅 confirmatory, 无 null / agnostic (S0, v4.2 P5)
**Timestamp**: 2026-04-22
**Anti-pattern**: spec.md 只给 6 条 H-positive (如 H1 原研金额下降), 没有对应的 H-null (H0_1 β₂=0) 和 direction-agnostic 假设 — 导致"6/6 全中"的判定掩盖了实质符号翻转问题。
**Detection**: `hypothesis_table.csv` 中 `H_null_count != H_positive_count` OR `H_agnostic_count == 0`.
**Prevention**: `templates/spec_template.md §3` 强制三层结构; S0-C5 硬约束.
**Reference**: LRN-032

## ERR-028: Golden Master 被封印时降级为"方向一致" (S5, v4.2 P6)
**Timestamp**: 2026-04-22
**Anti-pattern**: 当论文 β 不可读取时, 把成功阈值降为"方向一致", 结果 20.8% β 相对差<10% 且 25% 符号翻转的研究也能声称"方法学可行"。
**Detection**: `criteria.json stages.S5.criteria.S5-C6.golden_master` 是否包含三层 `tier_1/2/3`; 仅 tier_1 而忽略 2/3 → FAIL.
**Prevention**: 三层锚点永远至少 2 层活跃: tier_2 (arithmetic identities) 和 tier_3 (domain facts) 与 tier_1 无关, 被封印不影响其打分。
**Reference**: LRN-033

## ERR-029: S3 SKIP LLM 时失去独立第二来源 (S3, v4.2 P7)
**Timestamp**: 2026-04-22
**Anti-pattern**: 源 CSV 已含结构化字段 → S3 SKIP LLM 提取 → 仅信任源 CSV 自述 → 错误的"中选"标签 (v4.1 的 `扩围中选未中选_NEW` 全时打标) 无独立验证者发现。
**Detection**: `pipeline.json.stages[S3].skip_llm_fallback.crosscheck_mandatory == true` + `data/policy_facts_crosscheck.json` 产出物存在; 缺失 → FAIL.
**Prevention**: 即使 SKIP LLM, 也必须跑 `scripts/policy_facts_crosscheck.py` 对齐 `knowledge/policy_facts/*.json`, 错配率 >1% 触发 mid_check escalation.
**Reference**: LRN-034, criteria.json S3-C5
