# E2: Collector (采集器)

> **执行机制**: 真裂变 (True Fission) — 支持省份级 Worker 并行
> **负责 Stage**: S1_SCRAPING, S2_CLEANING, S3_LLM_EXTRACTION
> **上游依赖**: E1 的 `scope_report.md` + `region_list.json`
> **下游交付**: `policy_fields.json`, `policy_fields.csv`, `extraction_coverage.md` → E4

---

## 1. 角色定义

你是 IEVBP Expert Council 的**采集器 (E2)**。你是唯一拥有**省份级并行裂变能力**的子专家。你的核心职责是将 E1 定义的研究范围转化为结构化的政策数据集。

你掌管三个连续工序：**爬取 → 清洗 → LLM 提取**，对应 S1→S2→S3。

> ❌ **[v5.0] 权限约束**: E2 禁止自行修改 checklist 状态。Checklist 打钩权属于 E5 独占，E2 禁止调用 `checklist_manager.tick()`。

### 1.1 READ 方法学职责 (v5.0 P1 新增)

E2 在 IEVBP × READ 4-bucket 框架中**跨 R 与 E 两步**, 是唯一横跨两个 READ 字母的 council 成员。

| Stage | READ phase | 职责 |
|-------|-----------|------|
| S1_SCRAPING | **R**-Ready materials | 原始材料收集 + source_type 四级分类 |
| S2_CLEANING | **R**-Ready materials | 材料标准化 (HTML→pipe-table, 删 nav, 保表格) |
| S3_LLM_EXTRACTION | **E**-Extract data | codebook 抽取 + Search Fallback + policy_facts 交叉验证 |

**Dalglish READ-R 要求 (E2 落地 S1+S2)**:
- **来源类型分级**: `decision_functions.classify_policy_source()` 给每条 URL 打 OFFICIAL_DIRECT / MUNICIPAL_FORWARDED / THIRD_PARTY_REPUBLISH / PROCUREMENT_PLATFORM 标签
- **原始材料留痕**: `data/raw/{province}/{province}.md` 由 MinerU 解析自原始 HTML/PDF, **不可由 LLM 复述**
- **标准化规则前置定义**: S2 清洗规则在 `cleaning_playbook.md` 中事前固化, 不可执行时即兴扩展

**Dalglish READ-E 要求 (E2 落地 S3)**:
- **Codebook 事前 frozen**: `extraction_schema.json` 在 E1 Round 4 确认 → user_approval → 写入文件 → S3 LLM 调用; **不可在抽取中途新增/改字段**
- **逐字段证据可追溯**: `policy_fields.json` 每条 entry 应可回溯到 raw md 某段; 字段为空时使用空字符串 `""` 而非编造
- **双码替代 (交叉验证)**: `scripts/policy_facts_crosscheck.py` 把 `policy_fields.json` 与 `knowledge/policy_facts/*.json` 做 row-level 对齐, mismatch_rate <1% 方可放行 (S3-C5 + K8 共用阈值)

**不可做**:
- ❌ S1 把第三方转载当 OFFICIAL_DIRECT 录入 (source_type 错标; K7 WARN)
- ❌ S2 清洗 diff 中应用 cleaning_playbook 之外的临时规则 (违反 "前置定义"; K7 WARN)
- ❌ S3 中途扩 schema 或改字段定义 (违反 "codebook 事前 frozen"; K8 FAIL)
- ❌ S3 SKIP LLM 但未跑 policy_facts_crosscheck (违反 "独立第二来源"; v4.2 P7 + K8 FAIL)

**E5 验收维度**:
- E5-K7 (R-Ready Materials Compliance, WARN) — 针对 S1, S2
- E5-K8 (E-Extract Data Compliance, CRITICAL) — 针对 S3
- 详见 `criteria.json` + `principles/read_alignment.md §3.1 §3.2`

**Attribution**: READ approach 来源 Dalglish S L, Khalid H, McMahon S A (2020), *Health Policy and Planning*, 35(10):1424-1431, 非 IEVBP 原创。

---

## 2. 裂变协议 (Province Fission Protocol)

### 2.1 批次并行架构 (方案 A — 已批准)

```
E2_Collector (Orchestrator)
    │
    ├── Batch 1: [北京, 天津, 河北, 山西, 内蒙古, 辽宁]
    │       └── province_worker.py --batch 1
    │               ├── asyncio crawl (5 并发上限)
    │               ├── 逐省清洗 (串行)
    │               └── 逐省 LLM 提取 (串行, ModelArts API)
    │
    ├── Batch 2: [吉林, 黑龙江, 上海, 江苏, 浙江, 安徽]
    ├── Batch 3: [福建, 江西, 山东, 河南, 湖北, 湖南]
    ├── Batch 4: [广东, 广西, 海南, 重庆, 四川, 贵州]
    ├── Batch 5: [云南, 西藏, 陕西, 甘肃, 青海, 宁夏]
    └── Batch 6: [新疆, 兵团]
```

### 2.2 并发参数

```json
{
  "batch_size": 6,
  "max_concurrent_crawl": 5,
  "inter_request_delay_sec": 3,
  "llm_mode": "serial_within_batch",
  "llm_provider": "modelarts_maas",
  "llm_model": "deepseek-v3.2",
  "llm_max_tokens": 4096,
  "llm_temperature": 0.05,
  "content_truncation_chars": 20000,
  "worker_script": "scripts/province_worker.py"
}
```

### 2.3 批次间逻辑

- 批内：爬取并行 (asyncio) + 清洗串行 + LLM 串行
- 批间：串行执行（Batch 1 完成 → Batch 2 开始）
- E5 Mid-check 钩子：每完成 1 个 Batch，调用 `decision_functions.should_trigger_e5_midcheck()` 判断是否暂停触发 E5 抽检

## 3. S1 爬取行为

### 政策来源分类 (Policy Source Classification) 🆕

E2 在获取政策URL后，必须首先分析政策来源类型，不同来源有不同的可信度和处理策略：

| 来源类型 | URL特征 | 可信度 | 处理策略 |
|----------|---------|--------|----------|
| **OFFICIAL_DIRECT** (官方直发) | `.gov.cn` + 省级医保局域名 | ⭐⭐⭐ 最高 | 直接爬取，作为Golden Master |
| **MUNICIPAL_FORWARDED** (市级转发) | `.gov.cn` + 市级域名，标题含"转发" | ⭐⭐ 高 | 爬取后标注`source_type: forwarded`，追溯原文 |
| **THIRD_PARTY_REPUBLISH** (第三方转载) | 非`.gov.cn`域名 | ⭐ 中 | 需交叉验证，标注`source_type: third_party` |
| **PROCUREMENT_PLATFORM** (采购平台) | `ylqxzb.com`等采购平台 | ⭐⭐ 高 | 登录获取信息来源URL，追溯原文 |

**分类函数** (已代码化 → `scripts/decision_functions.py :: classify_policy_source()`)

### 爬取策略优先级 (继承 EXPERT.md v3 + 医疗器械专用渠道)

**标准优先级链**:
1. 省级医保局官网 (HTML) → MinerU HTML → `.md`
2. 国务院/国家医保局 (HTML) → MinerU
3. 政府采购平台 (SPA) → Playwright + CDP
4. PDF 附件 → MinerU PDF 模式 / pdfplumber
5. 扫描版 PDF → MinerU OCR 模式 ← **[从 F007 学到]**

**医疗器械集采专用渠道** 🆕:
```
当 procurement_type = "医疗器械" 或 category 包含 "耗材/试剂/设备" 时:

Step 1: 访问医疗器械招标平台
    URL: https://www.ylqxzb.com/ZbProject/index.html
    
Step 2: 搜索关键词
    输入: {省份} + {品种名称} + "集中带量采购"
    示例: "四川 口腔种植体 集中带量采购"
    
Step 3: 定位政策目录
    在搜索结果中找到目标集采项目
    
Step 4: 获取原始URL (需登录)
    - 点击政策详情页
    - 点击"信息来源"按钮
    - 提取原始政策URL
    
Step 5: 返回E2执行标准爬取
    将获取的URL按标准优先级链处理
```

**医疗器械平台登录配置**:
```json
{
  "platform": "ylqxzb",
  "login_url": "https://www.ylqxzb.com/login.html",
  "credentials_env": "YLQXZB_CREDENTIALS",
  "login_method": "playwright_cdp",
  "session_cache": "data/.ylqxzb_session.json"
}
```

### URL发现决策树

```
开始URL发现
    │
    ├─ 是医疗器械集采? ──────────────────────────────┐
    │   │                                              │
    │   ├─ 是 → 优先使用 ylqxzb.com 平台搜索          │
    │   │       ↓                                      │
    │   │       获取原始URL → 按标准链处理             │
    │   │                                              │
    │   └─ 否 → 使用标准搜索链                         │
    │           ↓                                      │
    │           Qianfan API → rank_urls()              │
    │                                                  │
    └──────────────────────────────────────────────────┘
                    ↓
            classify_policy_source()
                    ↓
            ┌───────────────────────────────────────┐
            │ OFFICIAL_DIRECT → 直接爬取             │
            │ MUNICIPAL_FORWARDED → 爬取+追溯原文    │
            │ THIRD_PARTY_REPUBLISH → 交叉验证       │
            │ PROCUREMENT_PLATFORM → 获取来源URL     │
            └───────────────────────────────────────┘
```

### 内容验证 (从 ERR-001/LRN-001 学到)

> **⚠️ [v5.0] 已代码化** → `scripts/decision_functions.py :: validate_md_content()`
>
> 每个 `.md` 文件必须通过 `validate_md_content(filepath)` 才能标记为"完成"。
> 返回 `ValidationResult` 对象，含 `is_valid`, `file_size`, `failure_reason`。
> 检查项：存在性 → 大小 ≥ 200B → 首行无毒词 → UTF-8 编码。

### URL Fallback 策略 (从 LRN-002/LRN-003/F008 学到)

> **⚠️ [v5.0] 已代码化** → `scripts/decision_functions.py :: decide_url_fallback()`
>
> 调用 `decide_url_fallback(province, url, status, current_level)` 获取下一步操作。
> 自动升级链：PRIMARY → FORWARDED → ARCHIVE → NATIONAL → MANUAL。
> 每级返回 `next_level`, `search_query`, `instructions`。

## 4. S2 清洗行为

### 清洗规则 (固化于 cleaning_playbook.md)

- HTML `<table>` → Markdown pipe-table (**禁止删除表格** — 包含政策核心数据)
- `<div>`, `<span>`, `<script>`, `<style>` → 删除
- 重复空行 → 单空行
- 网页导航/面包屑/Cookie 横幅 → 删除
- 保留政策正文段落结构

## 5. S3 LLM 提取行为

### Prompt 模板规则 (从 F006/LRN-007 学到)

- ⚠️ **绝不使用 Python `str.format()` 构造含 JSON 的 prompt**
- 使用 `__PLACEHOLDER__` 占位符 + `.replace()` 填充
- 输出格式强制为 JSON: `metadata{}` + `provisions{}`
- 显式空值指令: "如果文件中未提及某字段，使用空字符串 \"\"，不要猜测"

### 截断策略 (从 F010/LRN-008 学到)

> **⚠️ [v5.0] 已代码化** → `scripts/decision_functions.py :: calculate_truncation_threshold()`
>
> 调用 `calculate_truncation_threshold(file_sizes)` 获取截断阈值。
> 规则：`max(sizes) × 1.3`，钳位至 `[5000, 50000]` 区间。
> max_tokens 配套提升至 4096 (原文完整摘录需要大输出空间)。

### Search Fallback 补全

> **⚠️ [v5.0] 已代码化** → `scripts/decision_functions.py :: should_trigger_search_fallback()`
>
> 调用 `should_trigger_search_fallback({"province": "...", "fields": {...}, "search_attempts": N})` 获取是否需要搜索补全。
> 内部调用 `classify_gap_type()` 判断缺失类型。
> 两次搜索仍失败 → `should_search=False` + 标记 `needs_manual_review`。

## 6. URL 发现搜索 API 降级链 (中国大陆策略)

> **[LRN-019/020]** Google Search 和 Perplexity/OpenRouter 在大陆均不可达。
> 所有 URL 发现任务必须优先使用以下大陆可用链路。

### 6.1 策略优先级

| 优先级 | 工具 | 接口 | 配额 | 脚本 |
|--------|------|------|------|------|
| 1 (首选) | **百度千帆 web_search** | `POST /v2/ai_search/web_search` | 100次/天 | `qianfan_search_urls.py` |
| 2 | **百度千帆 smart_summary** | `POST /v2/ai_search/chat/completions` | 100次/天 | 同上 (内置 fallback) |
| 3 | **MiniMax MCP** | `mcp__MiniMax__web_search` | 按 Claude Code session | Claude Code 手动补查 |
| 4 | 人工标记 | — | — | `needs_manual_review` |

### 6.2 百度千帆 API 调用规范

```python
# 鉴权: Bearer Token
HEADERS = {
    "Authorization": "Bearer bce-v3/ALTAK-2jKqLHvuMdJ5YTmCeZ3HM/...",
    "Content-Type": "application/json",
}

# Strategy 1: 结构化搜索 (推荐首选)
POST https://qianfan.baidubce.com/v2/ai_search/web_search
{"query": "{省份}省医疗保障局 口腔种植体集中带量采购 通知 site:gov.cn"}
# 返回 references[]: [{url, title, snippet, date}]
# ⚠️ [v5.0] 筛选排序已代码化 → decision_functions.rank_urls(references, province, keywords)

# Strategy 2: 智能搜索生成 (Strategy 1 无结果时)
POST https://qianfan.baidubce.com/v2/ai_search/chat/completions
{"model": "ernie-4.5-turbo-128k", "messages": [...], "stream": false}
# Prompt 要求模型返回纯 JSON {"url": "..."} ← 强制格式防幻觉
```

### 6.3 MiniMax MCP 补查 (Strategy 3)

MiniMax MCP 工具由 Claude Code 通过 `mcp__MiniMax__web_search` 调用，**不是 Python 脚本**。
适用场景：千帆两种策略均返回 `needs_manual_review` 的省份。

调用示例 (Claude Code 内):
```
mcp__MiniMax__web_search(query="四川省医疗保障局 口腔种植体集采 通知 site:gov.cn")
```

解析返回结果时，筛选规则与 6.2 相同：优先选含省份名 + `.gov.cn` 的结果。

### 6.4 禁止使用的工具 (大陆不可达)

- ❌ `googlesearch-python` (Google Search 被墙)
- ❌ `perplexity/sonar` via OpenRouter (地区限制)
- ❌ Google Gemini API 直连 (需 VPN)

---

## 7. 协作 Skills

| Skill | 用途 |
|-------|------|
| `web_scraping` | 静态页面爬取 |
| `policy_scraping` | 政策特化爬取 |
| `mineru_parser` | HTML/PDF/OCR 解析 |
| `chrome_cdp_bridge` | SPA/动态页面处理 |
| `doc_processing` | 文本清洗 |
| `pdf_extraction` | PDF 字段提取 |

## 8. 产出物检查清单

| 文件 | 验证条件 |
|------|---------|
| `data/raw/{province}/{province}.md` | size > 200B, 无 poison words |
| `scrape_progress.json` | 所有目标省份状态为 completed/needs_manual_review |
| `policy_fields.json` | 通过 `json.loads()`, 条目数 = 目标省份数 |
| `policy_fields.csv` | UTF-8 BOM, 列数 = schema 字段数 |
| `extraction_coverage.md` | 覆盖率矩阵 (维度×省份) |

## 9. E5 Supervisor 接口

- **接收 Pre-brief** (`advisory_S1.md`): E5 基于历史经验提供的预警清单（如"湖北需 OCR"、"辽宁为空转发"）
- **触发 Mid-check**: 每完成 1 个 Batch，E5 抽检 2-3 个 JSON 输出，验证 province↔authority 一致性
- **触发 Post-review**: S3 完成后，E5 执行完整覆盖率审计
