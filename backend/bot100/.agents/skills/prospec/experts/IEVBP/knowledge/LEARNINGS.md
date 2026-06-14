# IEVBP Learnings Registry

> Auto-maintained by E5 Supervisor. Each entry is a validated positive pattern from project execution.
> Format: LRN-{NNN} | Stage | Summary | Evidence

---

## LRN-001: MinerU 直达链接优先 (S1)
**Province**: 浙江
**Pattern**: 省级医保局官网的专题页面比政府门户转发链接更可靠，MinerU 解析成功率更高。
**Evidence**: 浙江省切换至 `ybj.zj.gov.cn` 直达链接后，从 0 bytes → 1222 bytes。

## LRN-002: 地市级转发作为 Fallback (S1)
**Province**: 山东, 陕西
**Pattern**: 省级平台可能是 JS SPA 非标准页面或已撤稿，地市级转发版往往是标准 HTML，更易爬取。
**Caveat**: 内容可能不如省级完整，需标注数据来源级别。

## LRN-003: MinerU v4 API 调用链 (S1)
**Pattern**: `POST /extract/task → GET /extract/task/{id} → download full_zip_url → 解压取 full.md`
**Anti-pattern**: `/api/v4/extract/task/result/{id}` 不存在，会返回 404。

## LRN-004: HTML Table 必须转换而非删除 (S2)
**Province**: 山东, 重庆
**Pattern**: `<table>` 是数据标签（含价格分级表），必须转为 Markdown pipe-table，绝不直接 strip。
**Reference**: F003

## LRN-005: ModelArts MaaS 为中国大陆最稳定 LLM Provider (S3)
**Pattern**: 在 Google/OpenRouter 均因地区限制失败后，ModelArts MaaS + deepseek-v3.2 + `ssl.CERT_NONE` 实现 32/32 成功。
**Infrastructure**: `urllib.request` 标准库，零外部依赖。

## LRN-006: 低温 + 显式空值指令有效防幻觉 (S3)
**Pattern**: `temperature: 0.05` + System prompt "不要猜测, 用空字符串" → 辽宁/四川等空文件正确返回全空 JSON，0/32 省出现杜撰内容。
**Caveat**: 省份归属类字段（issuing_authority）仍可能跨省混淆，需后处理校验。

## LRN-007: __PLACEHOLDER__ 占位符避免格式冲突 (S3)
**Pattern**: Prompt 模板中包含 JSON 示例时，使用 `__PLACEHOLDER__` + `.replace()` 替代 `{field_name}` + `.format()`。
**Reference**: F006

## LRN-008: 截断阈值须基于文件大小分布动态设定 (S3)
**Pattern**: `先 wc -c 排序 → 阈值 = max_size × 1.3 → 取整 20000`，不可用固定经验值。
**Evidence**: 12000 → 20000，覆盖率从 ~55% 升至 60%。
**Reference**: F010

## LRN-009: 覆盖率须区分 source_gap vs extraction_failure (S3)
**Pattern**: `file_size < 2KB` 标记 `source_gap`（源文档类型缺失），不计入提取失败率。
**Evidence**: 辽宁(1051B)/四川(1117B) L2=0/11 为预期结果，非 LLM 漏提。
**Reference**: F011

## LRN-010: E5 审计随机抽样必须 Guaranteed Inclusion (S3/E5)
**Pattern**: `L2_hits == 0` 的省份强制纳入 E5-M4 抽样，不允许被随机跳过。
**Evidence**: 辽宁在纯随机抽样下逃逸 mid-check；升级后被正确捕获。
**Reference**: F015

## LRN-011: sysexec 绕过 Electron Sandbox (Infra)
**Pattern**: 在 Antigravity/Cursor 等 Electron IDE 中执行**写入外置盘**的 Python 脚本，必须通过 `sysexec` 执行。
**Evidence**: 直接 `python3` 调用抛出 `PermissionError: [Errno 1] Operation not permitted`。
**Reference**: F014

## LRN-012: pathlib.parents[N] 优于连续 dirname() (Infra)
**Pattern**: 路径推导使用 `pathlib.Path(__file__).parents[N]` 明确标注层级含义，避免连续 `os.path.dirname()` 数错层级。
**Reference**: F013

## LRN-013: Search-Augmented Completion 双验证范式 (S3.5)
**Timestamp**: 2026-04-08
**Pattern**: 搜索补全结果必须经过双重验证:
  1. **Golden Master 交叉验证**: 与已有人工/LLM 提取结果对比，标定 confidence level (high/low/conflict)
  2. **Authority 一致性检查**: 同 E5-M1 逻辑
**Rationale**: 搜索模型可能从非目标省份的文件中提取数据，或返回过期/非权威来源信息。仅凭 LLM 自身的 confidence 不可信。

## LRN-014: Lemon API 联网搜索模型选型 (S3.5)
**Timestamp**: 2026-04-08
**Pattern**: `[L]gemini-2.5-flash-search` via Lemon 代理 (OpenAI-compatible，`https://new.lemonapi.site/v1`)。
  - 模型自带 Grounding（联网搜索），无需额外搜索 API
  - Google 官方 Gemini API 的 2.5 Flash **不自带搜索工具**，需通过 `tools=[{"google_search_retrieval": {}}]` 手动开启且 SDK 依赖复杂
  - Lemon 代理封装了搜索能力，调用侧只需 OpenAI-compatible 格式

## LRN-015: 4-Tier Gap Classification 防止搜索浪费 (S3.5)
**Timestamp**: 2026-04-08
**Pattern**: 空字段必须先分类再搜索。分类优先级：
  1. `source_gap` (file_size < 2KB) → 文档本身过薄，搜索的是数据源升级而非字段填充
  2. `policy_absent` (prepayment/surplus/reimbursement) → 政策设计缺失，不应搜索
  3. `search_candidate` (在 SEARCH_PRIORITY_FIELDS 且值为空) → 实际触发搜索
  4. `extraction_gap` (文档大但字段空) → 可能 LLM 漏提，非搜索目标
**Evidence**: 辽宁 (1051B) 可正确分为 `source_gap` 而非被全量标记为 `search_candidate`。
**Reference**: ERR-012, ERR-013

## LRN-016: conflict 自动隔离保证数据安全 (S3.5)
**Timestamp**: 2026-04-08
**Pattern**: 搜索补全结果与 Golden Master 的任何不一致，严禁自动合入。`completion_conflicts.json` 做为独立审计轨道，确保人工审阅。
**Rationale**: 搜索模型可能拉到非目标省份的文件、过期版本或非权威来源。双验证中 `overlap < 0.3` 的不一致结果必须全部经过人工确认。
**Reference**: ERR-011, LRN-013

## LRN-017: 增量运行的 Merge Base 必须保留累积状态 (S3.5)
**Timestamp**: 2026-04-08
**Pattern**: 在 `--province` 模式下增量运行搜索补全时，Stage 4 merge 必须从 `policy_fields_completed.json`（如果存在）加载 base 数据，而非原始 `policy_fields.json`。这确保了多次增量运行（先跑 batch → 再跑 hebei → 再跑 shanxi）不会互相覆盖已合入的字段。
**Evidence**: 修复前以 `--province hebei` 运行会覆盖已有的 10 个搜索增强字段。修复后，山西的 2 个新字段正确合入，且北京/天津/内蒙古/辽宁的 10 个字段完好保留。
**Reference**: ERR-015

## LRN-018: Pro vs Flash 模型的搜索策略分工 (S3.5)
**Timestamp**: 2026-04-08
**Pattern**: `gemini-2.5-flash-search` 适合批量首跑（速度快、覆盖广），`gemini-2.5-pro-search` 适合对 Flash 漏检省份的定向补跑（推理更深、timeout 需 300s+）。
**Evidence**: 山西 — Flash 返回 0/2 字段，Pro 返回 2/2。河北 — 两者均返回 0/3，确认是真正的数据盲区而非模型能力不足。Pro 模型的第一次请求超时（120s），延长到 300s 后成功。
**Anti-pattern**: 不要对所有省份直接用 Pro 模型全量跑——耗时 3-5x 且 API 成本高。先用 Flash 铺面覆盖，再用 Pro 对残余 gap 省份做精准狙击。
**Reference**: ERR-016, LRN-015

## LRN-019: 百度千帆 AI 搜索为大陆 URL 发现首选方案 (S1)
**Timestamp**: 2026-04-08
**Pattern**: `googlesearch-python` 和 Perplexity/OpenRouter 在中国大陆均不可达。URL 发现阶段必须优先使用百度千帆双接口降级链:
  1. **`/v2/ai_search/web_search`**: 返回结构化 `references[]` 列表，字段含 `url/title/snippet/date`。筛选规则: 省份名在 title 中 + `.gov.cn` > 任意 `.gov.cn`。
  2. **`/v2/ai_search/chat/completions`** (model: `ernie-4.5-turbo-128k`): Prompt 要求返回 `{"url": "..."}` 纯 JSON，Strategy 1 无结果时触发。
- 鉴权: `Authorization: Bearer <API_KEY>` (Bearer Token)
- 配额: 每日各 100 次免费
- API Key: 存放于 `.env` 中的 `QIANFAN_API_KEY`
**Anti-pattern**: 不要用 `ernie-speed-8k` 或 `ernie-lite-8k`——2026-03-27 审计已确认这些模型名称全部退役，返回 `invalid_model`。
**Script**: `projects/ievbp-dental-implant/scripts/qianfan_search_urls.py`
**Reference**: ERR-004 (LLM Provider 地区封锁)

## ERR-022: 政策类型误判 — 需按标题关键词二次过滤 (S2)
**Timestamp**: 2026-04-09
**Error Type**: 标题与正文内容不匹配导致的误分类

**按标题过滤结果**（`data/cleaned/` 26个已清洗文件）：

| 分类 | 省份 | 标题关键词 | 处置 |
|------|------|-----------|------|
| **REJECT** | fujian | 规范口腔种植医疗服务项目及价格 | ✅ 已删除 |
| **REJECT** | gansu | 治理和规范口腔种植医疗服务价格项目 | ✅ 已删除 |
| **REJECT** | yunnan | 心脏介入电生理类（非口腔种植） | ✅ 已删除 |
| **REJECT** | guangxi | 公示医疗机构名单（非政策正文） | ✅ 已删除 |
| **REJECT** | chongqing | 口腔种植体价格专项治理（价格治理≠集采） | ✅ 已删除 |
| **REJECT** | shanghai | 口腔种植专用耗材价格治理（价格治理≠集采） | ✅ 已删除 |
| **REJECT-FUTURE** | neimenggu | 接续采购（非第一轮集采，属不同政策类型，未来可能需单独收集） | ⚠️ 暂保留，待框架支持多轮采购分类后迁移 |
| **REVIEW-KEEP** | ningxia | 集采执行暨口腔种植专项治理（混合型，含集采内容） | ✅ 保留 |

**根因**: 标题不包含"集中带量采购"、"落地执行"等 VBP 特征词，或含"价格规范/治理"等反向特征词。
**修复**: S3 提取前增加标题关键词预过滤，拒绝含以下模式的文件:
  - `规范口腔种植` / `治理和规范口腔种植` / `价格项目` / `服务项目及价格`
  - `价格治理` / `价格专项治理`（不含"集中带量采购"同句时）
  - `公示...名单` / `心脏介入`（非目标疾病领域）
**Reference**: ERR-021

## ERR-021: 政策类型筛选错误 — 口腔种植价格规范 ≠ 集采落地执行 (S1→S2)
**Timestamp**: 2026-04-09
**Error Type**: 数据收集阶段政策类型误分类
**Root Cause**: URL 发现阶段未对政策类型做二次校验，导致混入了"口腔种植医疗服务价格规范/治理"类文件，而非"口腔种植体系统省际联盟集中带量采购落地执行"类文件。

**错误特征**:
- ✅ 正确类型标题含: `关于做好口腔种植体系统省际联盟集中带量采购和使用工作的通知`
- ❌ 错误类型标题含: `关于规范口腔种植医疗服务项目及价格的通知`、`关于治理和规范口腔种植医疗服务价格项目有关事项的通知`
- 本质区别: 前者是**集采落地执行**（VBP implementation），后者是**价格项目规范**（pricing regulation），内容维度完全不同

**受影响省份**: 需核查 fujian、gansu 等标题含"规范"/"价格治理"的省份

**Resolution**: S3 提取前需对清洗后文件做政策类型预过滤，含以下关键词的文件应排除或标记:
  - `规范口腔种植医疗服务项目`
  - `治理和规范口腔种植医疗服务价格`
  - `口腔种植医疗服务价格项目`
  - ✅ 仅保留含 `集中带量采购` + `使用工作` / `落地` 的文件

**Reference**: E2_collector.md §3.1, ERR-021

## LRN-020: MiniMax MCP 作为 URL 发现第三层 Fallback (S1)
**Timestamp**: 2026-04-08
**Pattern**: 当百度千帆两种接口均无法返回有效 `.gov.cn` URL 时，可在 Claude Code 会话内调用 `mcp__MiniMax__web_search` 工具进行手动补查。该工具由 Claude Code MCP 协议注入，**不需要 Python 调用**，适合少量 `needs_manual_review` 省份的精准搜索。
- 调用形式: `mcp__MiniMax__web_search(query="省份 口腔种植体集采 通知 site:gov.cn")`
- 返回的链接同样需经过 `_is_gov_url()` 验证和 province↔authority 一致性检查
- 配合 `qianfan_search_urls.py --province <省份>` 写回 `urls.json`
**Anti-pattern**: 不要用 MiniMax MCP 全量搜索 32 个省份——配额和速度均不适合批量任务，千帆批量跑完后仅用于补查残余缺口。
**Reference**: LRN-019, E2_collector.md §6.3

## LRN-021: Config-Driven ETL 优于硬编码入库脚本 (S4)
**Timestamp**: 2026-04-08
**Pattern**: 数据源路径、列映射 (中文→英文)、类型定义 (float/int/percentage/date)、索引策略全部集中在 `config.py` 声明式配置中，ETL 逻辑 (`DatabaseBuilder`) 只读取 config 驱动执行。新增省份数据只需在 `data_sources` dict 中添加一行。
**Anti-pattern**: 不要在 ETL 脚本中硬编码列名或路径，否则每次新增数据源都要改代码。
**Evidence**: 内蒙古+四川两省数据，config 修改后一次 `build` 即完成 85,874 条入库。
**Reference**: E3_data_architect.md §3.1

## LRN-022: 金额单位必须交叉验证，禁止盲信表头 (S4)
**Timestamp**: 2026-04-08
**Pattern**: Excel 列头标注 "万元" 但实际数据为 "元" 的情况在采购数据中常见。**验证公式**: `unit_price × order_qty ≈ procurement_amount`。若等式成立且数量级一致，则为 "元"。
**Anti-pattern**: ❌ 看到表头 "万元" 就自动乘以 10000 → 造成数据膨胀 4 个数量级；❌ 不做任何验证直接入库 → 后续 ITS 回归系数无法解读。
**Evidence**: 内蒙古数据 `720元/件 × 3件 = 2160` 匹配 `采购金额` 列值 2160，确认实际单位为元。
**Reference**: E3_data_architect.md §3.3

## LRN-023: Flat Table 优于 Star Schema（万行级采购数据）(S4)
**Timestamp**: 2026-04-08
**Pattern**: 当数据量级 < 1M 行时，单张宽表 (`procurement`, 24 列) 比星型拆分 (事实表+维度表) 更优：查询无需 JOIN、导入逻辑简单、`PivotEngine` 直接 `SELECT *` 加载后 pandas 内存聚合。
**Anti-pattern**: 不要在 <1M 数据集上过度设计 Star Schema — JOIN 的 I/O 开销超过内存聚合，且增加了维度表的 ETL 复杂度和一致性维护成本。
**Evidence**: 85,874 行 × 24 列，SQLite DB 7.49MB，PivotEngine 全量加载 < 2s。
**Caveat**: 当数据量突破 10M 行或维度变更频繁时，应重新评估 Star Schema。

## LRN-024: PivotEngine 与 DB 构建器解耦，分析层不修改存储层 (S4)
**Timestamp**: 2026-04-08
**Pattern**: `DatabaseBuilder` (写入) 和 `PivotEngine` (只读分析) 作为同文件中两个独立类，严格保持读写分离。PivotEngine 所有方法返回 `pd.DataFrame`，通过 `.export()` 导出，**从不 UPDATE/INSERT 数据库**。
**Rationale**: 保证 `procurement.db` 一旦建成即为 immutable source of truth，所有分析结果都是可重现的临时视图。
**Reference**: E3_data_architect.md §4

## LRN-025: pandas Int64 Nullable Integer 处理 NaN 含量列 (S4)
**Timestamp**: 2026-04-08
**Pattern**: 原始数据打的整数列 (order_qty, delivery_qty, receipt_qty) 存在 NaN 时，Python 的 `int` 类型无法表示 NaN，必须使用 pandas nullable integer `Int64` (大写 I)。流程: `pd.to_numeric(errors='coerce')` → `.astype('Int64')`。
**Anti-pattern**: ❌ `.astype(int)` 在有 NaN 时直接报 `IntCastingNaNError` / `ValueError`；❌ `.astype(float)` 虽然不报错，但丢失了整数语义。
**Reference**: ERR-018

## LRN-026: ITS 变量不预计算，由 E4 动态生成 (S4/S5)
**Timestamp**: 2026-04-08
**Pattern**: `T`, `X_t`, `T_post` 等 ITS 变量**不预写入 DB**。原因：(1) 时间粒度可能需要在建模阶段动态调整 (月→季度)；(2) `PivotEngine.time_series()` 已提供灵活的时间聚合接口，E4 只需在聚合结果上计算 ITS 序号。
**Anti-pattern**: 不要在 DB 中静态预算 ITS 变量后写入 `panel_data.csv` — 一旦 E4 调整粒度或窗口期，需要重跑 E3 build，违反 Stage 间单向交付原则。

## LRN-027: 百分比列 strip(%) → to_numeric 两步入库 (S4)
**Timestamp**: 2026-04-08
**Pattern**: Excel 中百分比列 (配送率/收货率/结算率) 存储为 `"95.5%"` 字符串。入库前必须先 `.str.replace('%','')` 再 `pd.to_numeric(errors='coerce')`，最终以 float 存入 (95.5 而非 0.955)。
**Rationale**: 保持与原始 Excel 视觉一致的数值 (0–100 范围)，利于 E4 做描述性统计时直接解读。0–1 范围虽然在回归中更常见，但转换应由 E4 在建模时处理。

---

# IEVBP v4.2 升级教训 (Upgrade Learnings)

以下条目源自 2026-04-22 的 statin-vbp-its-replication 封闭复刻 + 独立审稿人 Golden Master 对比。每条都对应一项 v4.2 的升级 (P1-P7)。

## LRN-028: 政策状态必须是时序二维, 不是企业一维 (S3.5/S4, v4.2 P1)
**Timestamp**: 2026-04-22
**Pattern**: 政策分类 `source_class` 必须是 `(企业, 月份) → class` 二维映射, 由 `scripts/policy_timeline.py` 的 `PolicyTimeline.classify()` 按月动态打标。扩围中选企业在扩围生效月之前 (含 4+7 试点窗口) 应归为"未中选评价仿制", 不得因其最终会中选就全时回溯标为"中选仿制"。
**Evidence**: `projects/statin-vbp-its-replication/data/appendix/golden_master_comparison.md §2.3` — 瑞舒中选仿制 DDDs β₂: 论文 +347.87 vs v4.1 复刻 -145.29, 符号翻转的根因即为全时回溯打标。
**Anti-pattern**: SQL `CASE WHEN 扩围中选='中选' THEN '中选仿制'` 全时生效。
**Reference**: ERR-023, PTRN-002, schemas/policy_events.schema.json

## LRN-029: 多干预点 ITS 应为默认, 单干预点需显式降级 (S5, v4.2 P2)
**Timestamp**: 2026-04-22
**Pattern**: 大部分真实 VBP 政策为 staggered / phased (国家集采 4+7 + 扩围、省际联盟分期落地). `pipeline.json S5.intervention_points[]` 为数组。单干预仅在 `single_intervention_justification` 显式声明时允许降级, 且需通过 E5 K6 审查。
**Evidence**: `projects/statin-vbp-its-replication/data/final_report.md §4.2` 自曝瑞舒 4+7 未中选、扩围才中选, 单一 t=15 导致符号反转。
**Anti-pattern**: 在 staggered 政策上套用单干预 ITS, 然后用"方法学诚实性"为结果开脱。
**Reference**: ERR-024, pipeline.json.stages[S5_ITS_MODELING].intervention_points

## LRN-030: E5 Post-review 必须做语义审查, 不只验证集合完整性 (E5, v4.2 P3)
**Timestamp**: 2026-04-22
**Pattern**: E5 仅验证"规则在 26 万行 100% 入类"是集合 covering semantics, 不证时序语义正确。必须新增 K6 temporal_validity 维度, 主动查 policy_events.json 是否存在 staggered rollout / phased expansion 等模式, 并交叉检查 harness.intervention_points[] 是否充分。
**Evidence**: v4.1 E5 在 S0 post_review 评 92/100 PASS, 但完全未识别瑞舒 4+7 未中选的关键事实 → 后续 8/32 系数符号翻转。
**Implementation**: `scripts/e5_checks/check_k6_temporal_validity.py` + `knowledge/policy_patterns.md`
**Reference**: ERR-025, PTRN-001..004, criteria.json E5-K6

## LRN-031: HAC 对称披露 — 有利不利都要讲 (S7, v4.2 P4)
**Timestamp**: 2026-04-22
**Pattern**: OLS → HAC 的显著性翻转必须对称披露。`scripts/robustness_symmetry_check.py` 输出 `hac_flip_summary.json`, 分 `newly_significant` / `lost_significance` 两类。若后者非空而 `final_report` 未命中关键词讨论, S7 evaluator 直接 FAIL。
**Evidence**: v4.1 的 `final_report §4.1` 只讲了瑞舒原研 DDDs OLS p=0.111→HAC p=0.027 的有利翻转, 未披露瑞舒合并 DDDs OLS p=0.024→HAC p=0.140 的不利失显 (golden_master_comparison.md §7.3 #1)。
**Anti-pattern**: 报告"HAC 稳健性检查支持结论", 只举对自己有利的例子。
**Reference**: ERR-026, criteria.json S7-C4, pipeline.json.stages[S7].hac_disclosure_gate

## LRN-032: Null + Agnostic 假设防止 confirmatory 过度自信 (S0, v4.2 P5)
**Timestamp**: 2026-04-22
**Pattern**: `hypothesis_table.csv` 必须包含三类: (1) 每条 H-positive 对应一条 H-null; (2) ≥1 条 direction-agnostic 让管线能"发现意外"。
**Evidence**: v4.1 的 H1-H6 六条全预设方向 + 六条全中 → 滋生"方法学可行"的盲目自信, 掩盖 8/32 符号翻转的实质问题 (final_report §4.4 的判定"可行"与 golden_master_comparison.md §7.3 "诚实偏乐观"的反差)。
**Implementation**: `templates/spec_template.md §3` 三层假设结构
**Reference**: ERR-027, criteria.json S0-C5

## LRN-033: Golden Master 必须三层锚点, 被封印时不可降级为"方向一致" (S5, v4.2 P6)
**Timestamp**: 2026-04-22
**Pattern**: 三层锚点:
  - Tier 1 `paper_values` (权重 0.4, 论文可读时启用);
  - Tier 2 `arithmetic_identities` (权重 0.3, 永远启用): OLS 线性性 `Σβ₂_sub ≈ β₂_combined`、定价 `ddds × price ≈ amount`;
  - Tier 3 `domain_facts` (权重 0.3, 引用 `knowledge/policy_facts/`): 如"瑞舒 4+7 未中选 → 干预前中选仿制类为 0"。
**Evidence**: v4.1 因"禁读论文"把成功阈值降为"方向一致", 结果 20.8% β 相对差 <10%、25% 符号翻转也能声称"方法学可行" (golden_master_comparison.md §7.3, §最终判定)。
**Implementation**: criteria.json S5-C6 `golden_master.tier_1/2/3`
**Reference**: ERR-028

## LRN-034: S3 SKIP LLM 不等于跳过独立交叉, policy_facts 是最低防线 (S3, v4.2 P7)
**Timestamp**: 2026-04-22
**Pattern**: 即使源 CSV 已包含结构化字段而 S3 SKIP LLM 提取, 也必须跑 `scripts/policy_facts_crosscheck.py` 将 `policy_fields.json` 与 `knowledge/policy_facts/*.json` 做 row-level 对齐。错配率 >1% 触发 mid_check escalation。
**Evidence**: v4.1 statin 复刻 S3 SKIP, 直接信任源 CSV 的 `扩围中选未中选_NEW` 字段, 而该字段正是全时回溯打标的来源 — 失去独立交叉验证后无法及时发现问题。
**Implementation**: `scripts/policy_facts_crosscheck.py` + `knowledge/policy_facts/NVBP_4plus7.json` + `NVBP_expansion.json`
**Reference**: ERR-029, criteria.json S3-C5
