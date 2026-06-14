# BOT100 使用说明

> **Policy & ITS Analysis Agent** — 医药政策研究自主代理
>
> 版本: v4.0 (Event-Driven Architecture) | Python >=3.10 | 跨平台 (macOS / Windows / Linux)

---

## 目录

1. [快速启动](#1-快速启动)
2. [v3→v4 升级摘要](#2-v3v4-升级摘要)
3. [核心架构](#3-核心架构)
4. [技能清单](#4-技能清单)
5. [ProSpec 命令与流程](#5-prospec-命令与流程)
6. [Expert 体系](#6-expert-体系)
7. [渠道集成](#7-渠道集成)
8. [CLI 参考](#8-cli-参考)
9. [配置参考](#9-配置参考)
10. [v4.0 Bug 修复清单](#10-v40-bug-修复清单)

---

## 1. 快速启动

### 1.1 环境准备

```bash
cd BOT100

# 创建虚拟环境
python3 -m venv venv            # Windows: python -m venv venv

# 激活
source venv/bin/activate        # Windows: venv\Scripts\activate

# 安装依赖
pip install -r requirements.txt

# 安装 Playwright 浏览器 (三级 Fetcher 的 Tier 3 需要)
playwright install chromium
```

### 1.2 环境变量

复制 `.env.example`（或直接编辑 `.env`），填入必需的 API Key：

| 变量 | 用途 | 必需 |
|------|------|------|
| `TG_BOT100_TOKEN` | Telegram Bot Token（你在 @BotFather 创建的 Bot） | Telegram 集成时 |
| `TG_BOT100_CHAT_ID` | Telegram 目标会话 | Telegram 集成时 |
| `FEISHU_WEBHOOK` | 飞书机器人 Webhook | 飞书推送时 |
| `ACTIVE_LLM_PROVIDER` | 主 LLM 提供商标签 (如 `SILICONFLOW`) | 推理模式时 |
| `SILICONFLOW_API_KEY` | SiliconFlow API Key | 按需 |

其余 LLM Provider (Deepseek / OpenAI / Anthropic / Gemini / MiniMax / 智谱) 为 fallback 备选，按需配置对应的 `<TAG>_API_KEY`。

### 1.3 启动方式

BOT100 v4.0 提供三种运行模式：

```bash
# 模式 1: Telegram 对话引擎 (主入口)
bot100 start            # 前台运行
bot100 start -d         # 后台守护进程

# 模式 2: 事件队列 Worker Daemon
python src/services/worker_daemon.py

# 模式 3: MCP Server (被其他 Agent 调用)
bot100 mcp
```

### 1.4 提交任务

**方式 A — SQLite EventQueue (推荐)**:
```bash
bot100 queue enqueue scrape '{"url": "https://www.nhsa.gov.cn/...", "profile": "policy"}'
```

**方式 B — 旧版文件接口 (自动桥接)**:
向 `{TEMP}/BOT100_Tasks/pending/` 写入 JSON 文件，FileBridge 自动摄入 SQLite 队列：

```json
{
  "task_id": "task_001",
  "target_bot": "BOT100",
  "action": "scrape",
  "params": {"url": "https://www.nhsa.gov.cn/art/2024/1/1/art_14_12345.html", "profile": "policy"}
}
```

**方式 C — Telegram 对话**:
直接向你绑定的 Bot 发送消息：
```
/scrape https://www.nhsa.gov.cn/art/2024/1/1/art_14_12345.html
```
或自然语言：`爬取 https://www.nhsa.gov.cn/...`

**方式 D — MCP 调用**:
任何 MCP 客户端通过 `tools/call` JSON-RPC 请求调用 `scrape` 工具；`scrape_policy` / `scrape_web` 仍作为兼容别名保留。

---

## 2. v3→v4 升级摘要

### Upgrade 1: Event-Driven Queue (SQLite WAL)

| 指标 | v3.0 (文件轮询) | v4.0 (事件队列) |
|------|----------------|----------------|
| 任务延迟 | 10,000ms (轮询间隔) | 0.3ms (Event 通知) |
| 并发安全 | 文件 rename 竞态 | SQL 事务原子 claim |
| 崩溃恢复 | 仅启动时扫描 running/ | `recover_stale()` 按时间戳精确恢复 |
| 优先级 | 无 | `priority DESC` 列索引 |
| 可观测性 | 数文件 | `queue.metrics()` → pending/running/done/failed |
| 向后兼容 | — | FileBridge 自动桥接旧格式文件提交 |

**新增文件**:
- `src/event_queue.py` — `EventQueue` + `FileBridge` + `EventDrivenConsumer`
- `src/services/worker_daemon.py` — 从 `TicketConsumer` 升级为 `EventDrivenConsumer`

**CLI 新命令**:
- `bot100 queue status` — 查看队列深度
- `bot100 queue enqueue <action> [params]` — 手动提交任务

### Upgrade 2: MCP Server

BOT100 从独立 Bot 升级为可组合的能力平台:

| 能力 | 实现 |
|------|------|
| 协议 | MCP 2024-11-05 (JSON-RPC 2.0 over stdio) |
| 工具 | 全部 10 个 BaseTool 自动注册 |
| Schema | 标准 JSON Schema (`required` 数组, `properties` 清洁) |
| 上下文 | ContextRouter 按 action 自动注入领域知识 |
| 权限 | `approve` 级工具返回 `isError` + 原因说明 |
| 资源 | `data/` 子目录 + `memory/INDEX.md` |
| 零依赖 | 纯 stdlib 实现, 无需 `mcp` 包 |

**新增文件**:
- `src/mcp_server.py` — `MCPServer` 实现
- `run_mcp.py` — 入口脚本

**CLI 新命令**:
- `bot100 mcp` — 启动 MCP Server

### Upgrade 3: Telegram 对话引擎

BOT100 从只能**推送** (sendMessage) 升级为能**倾听、思考、回应**：

| 能力 | 实现 |
|------|------|
| 监听 | Long-polling (30s timeout) |
| 指令解析 | 斜杠命令 (`/scrape`, `/its`, ...) + 自然语言正则 + LLM 意图分类 |
| 执行 | 直接路由到 HarnessRuntime (含 ContextRouter 注入) |
| 流式回复 | `editMessageText` 打字机效果 + 工具执行状态实时刷新 |
| 安全 | `TG_BOT100_CHAT_ID` 白名单 + 首信任自动注册 |

**新增文件**:
- `src/telegram_bot.py` — `TelegramBot` 对话引擎
- `run_telegram.py` — 入口脚本

---

## 3. 核心架构

### 3.1 Agent 行政文件体系

BOT100 的身份和行为准则不集中在单一文件中，而是分形为多个解耦的原子文件：

| 文件 | 职责 | 加载时机 |
|------|------|----------|
| `CLAUDE.md` | P0 硬约束 + ProSpec 调度 + LLM 配置架构 + 目录结构 | 每次 session 全量加载 (Layer 2) |
| `IDENTITY.md` | 身份界定 + 核心职能 + 启动协议 | Core Layer 静态加载 |
| `SOUL.md` | 价值观: 严谨中立 / 模型精准 / 全渠道适配 | Core Layer 静态加载 |
| `TOOLS.md` | 工具能力边界定义 | Core Layer 静态加载 |
| `USER.md` | 用户偏好与沟通风格 | Core Layer 静态加载 |
| `BOT_MANIFEST.json` | 向 Gateway / Agent Council 宣告的元数据 | 外部系统读取 |
| `USAGE.md` | 本文件 (使用说明 + 架构文档) | 按需查阅 |

### 3.2 三层动态上下文路由 (ContextRouter)

定义在 `config/context_manifest.json`（可选：仓库根 `context_manifest.json` 覆盖），由 `src/context_router.py` 实现：

```
┌────────────────────────────────────┐
│  Layer 1: Core (每次必加载)         │
│  IDENTITY.md + SOUL.md + TOOLS.md  │
│  + memory/INDEX.md (≤150 行)       │
├────────────────────────────────────┤
│  Layer 2: Domain (按 action 触发)   │
│  scrape_* → scraping_patterns.md   │
│  run_its  → its_methodology.md     │
│  prospec_*→ PROSPEC.md + harness   │
│  深度研究  → policy_framework.md    │
│  broadcast→ channel_api_services   │
├────────────────────────────────────┤
│  Layer 3: Memory (末端学习注入)     │
│  LEARNINGS.md (tail 50 行)         │
│  ERRORS.md (tail 20 行)            │
│  self_improving.md (full ≤100 行)  │
└────────────────────────────────────┘
```

**Token 预算控制**: ContextRouter 使用 CJK 感知的 Token 估算器 (`_estimate_tokens`)：CJK 字符 ≈ 1.5 tok/char，ASCII ≈ 0.25 tok/char。组装后的 payload 若超出 4000 token 预算，执行二分截断并附加 `[CONTEXT TRUNCATED]` 标记。

### 3.3 执行管线

```
Ticket / Telegram / MCP
  ↓
ContextRouter.resolve(action) → 三层上下文组装
  ↓
HarnessRuntime → ActionClassifier
  ├─ deterministic → RuleBasedExecutor (零 token, 1:1 映射)
  └─ reasoning     → LLMDrivenExecutor (多模型 fallback, 流式支持)
  ↓
BaseTool.execute(input, context) → ToolExecutionResult
  ↓
SessionStore 记录 trace → 结果回写 (Queue / Telegram / MCP)
```

**双执行器模型**:
- **RuleBasedExecutor**: 9 个确定性 action — 直接调用对应 Tool，零 LLM 开销。
- **LLMDrivenExecutor**: 2 个推理型 action (`run_its_analysis`, `prospec_resume`) — LLM 规划多步 tool_use 链，支持 `run()` 同步模式和 `run_stream()` SSE 流式模式。

**ActionClassifier 分类表** (`executors.py`):

| Action | 类型 | 执行器 |
|--------|------|--------|
| `scrape` | deterministic | RuleBasedExecutor |
| `scrape_policy` | deterministic | RuleBasedExecutor |
| `scrape_web` | deterministic | RuleBasedExecutor |
| `parse_pdf` | deterministic | RuleBasedExecutor |
| `read_file` | deterministic | RuleBasedExecutor |
| `self_check` | deterministic | RuleBasedExecutor |
| `broadcast_findings` | deterministic | RuleBasedExecutor |
| `prospec_status` | deterministic | RuleBasedExecutor |
| `circuit_breaker_escalate` | deterministic | RuleBasedExecutor |
| `trigger_kairos_dream` | deterministic | RuleBasedExecutor |
| `run_its_analysis` | reasoning | LLMDrivenExecutor |
| `prospec_resume` | reasoning | LLMDrivenExecutor |

**LLM Fallback 链**: 在 `llm_config.json` 的 `priority` 字段定义，默认顺序：
```
SiliconFlow (GLM-5) → Deepseek → OpenAI (GPT-4o) → Anthropic (Claude Sonnet 4) → Gemini (2.5 Flash) → MiniMax (M1) → 智谱 (GLM-4-Plus)
```

### 3.4 注册工具

来自 `src/harness/tools/`，在 `integration.py` 中统一注册：

| 工具 | 文件 | 权限 | 说明 |
|------|------|------|------|
| `scrape` | `scrape.py` | notify | 规范抓取工具，支持 `profile=auto|policy|web` |
| `scrape_policy` | `scrape_policy.py` | notify | 兼容别名，等价于 `scrape profile=policy` |
| `scrape_web` | `scrape_web.py` | notify | 兼容别名，等价于 `scrape profile=web` |
| `parse_pdf` | `parse_pdf.py` | auto | PDF 逐页文本/表格提取 |
| `run_its_analysis` | `run_its.py` | notify | ITS 分段线性回归 |
| `broadcast_findings` | `broadcast.py` | approve | 全渠道结果分发 |
| `circuit_breaker_escalate` | `escalate.py` | approve | ProSpec 熔断紧急通知 |
| `self_check` | `self_check.py` | auto | 系统健康自检 |
| `read_file` | `read_file.py` | auto | 安全读取 data/ 文件 |
| `prospec_status` | `prospec_status.py` | auto | ProSpec 项目进度查询 |
| `trigger_kairos_dream` | `kairos_dream.py` | auto | 记忆整理触发 |

**权限等级**:

| 等级 | 含义 | MCP 行为 |
|------|------|----------|
| `auto` | 自动执行 | 正常返回结果 |
| `notify` | 执行后通知用户 | 正常返回结果 |
| `approve` | 需用户批准 | 返回 `isError` + 原因说明，拒绝执行 |

### 3.5 事件队列 (Event-Driven Queue)

`src/event_queue.py` 实现的 SQLite WAL 事件队列，取代 v3.0 的文件轮询：

**EventQueue API**:

```python
from event_queue import EventQueue

queue = EventQueue(db_path="data/queue.db")

# Producer
tid = queue.enqueue("scrape", {"url": "...", "profile": "auto"}, priority=1)

# Consumer (blocks up to timeout seconds)
ticket = queue.claim("BOT100", timeout=5.0)

# Complete / Fail
queue.complete(ticket["id"], {"status": "ok"})
queue.fail(ticket["id"], "error message")

# Maintenance
queue.recover_stale("BOT100", max_age_seconds=300)  # 恢复崩溃遗留的 running 票
queue.archive_old(max_age_days=30)                   # 清理旧 done/failed 票
queue.metrics()  # → {"pending": 2, "running": 1, "done": 45, "failed": 3}
```

**FileBridge**: 后台线程 (daemon)，轮询 `{TEMP}/BOT100_Tasks/pending/` 目录，自动将 JSON 文件摄入 SQLite 队列。确保外部工具 (Claude Code / 其他 BOT) 的老接口无缝兼容。

**tickets 表 Schema**:
```sql
CREATE TABLE tickets (
    id           TEXT PRIMARY KEY,
    target_bot   TEXT NOT NULL,
    action       TEXT NOT NULL,
    params       TEXT NOT NULL DEFAULT '{}',
    status       TEXT NOT NULL DEFAULT 'pending',   -- pending/running/done/failed
    priority     INTEGER DEFAULT 0,
    created_at   TEXT NOT NULL,
    claimed_at   TEXT,
    completed_at TEXT,
    output       TEXT,
    error        TEXT,
    worker_id    TEXT
);
CREATE INDEX idx_pending ON tickets(status, target_bot, priority DESC, created_at);
```

### 3.6 MCP Server

`src/mcp_server.py` 实现的 MCP Server，将 BOT100 从独立 Bot 升级为可组合的能力平台。

**协议**: MCP 2024-11-05 (JSON-RPC 2.0 over stdio)

**生命周期**:
```
Client → initialize (clientInfo)
Server ← serverInfo (BOT100 v4.0.0) + capabilities (tools, resources)
Client → initialized
Client → tools/list
Server ← {tools: [{name, description, inputSchema}, ...]}
Client → tools/call {name, arguments}
Server ← {content: [{type: "text", text: "..."}]}
```

**Claude Code 集成**:
```json
// .claude/settings.json
{
  "mcpServers": {
    "bot100": {
      "command": "python",
      "args": ["/path/to/BOT100/run_mcp.py"]
    }
  }
}
```

**暴露能力**:

| MCP 方法 | 说明 |
|----------|------|
| `tools/list` | 列出注册工具 + JSON Schema |
| `tools/call` | 执行工具 (`approve` 级返回 `isError`) |
| `resources/list` | `data/` 子目录 + `memory/INDEX.md` |
| `prompts/list` | 空 (预留) |

---

## 4. 技能清单

### 4.1 scrape — 统一 URL 抓取

**定义**: 单 URL 抓取工具，按 `profile=auto|policy|web` 选择验证规则、默认输出目录和二进制处理逻辑。

**流程**:
1. 规范化 URL 并生成 12 位哈希
2. `auto` 优先按 `.pdf`、政府域名、黑名单和关键词嗅探解析为 `policy` 或 `web`
3. PDF/DOCX 走二进制下载并做最小大小验证
4. HTML 走三级 Fetcher → Markdown 抽取
5. `policy` 使用最小长度 + 关键词阈值；未达标时保存 `html_unvalidated` 并返回 failed
6. `web` 对抽取不足的页面保存 `html_partial` 并返回 success

**Ticket 示例**:
```json
{
  "action": "scrape",
  "params": {"url": "https://www.nhsa.gov.cn/art/2024/1/1/art_14_12345.html", "profile": "auto"}
}
```

`scrape_web` 是兼容别名，等价于 `scrape` + `profile=web`。

### 4.2 policy_scraping — 政策文件抓取兼容别名

`scrape_policy` 是兼容别名，等价于 `scrape` + `profile=policy`，保留旧的 action 名和输入 schema。

### 4.3 web_scraping — 通用网页抓取兼容别名

**定义**: 对任意 URL 执行 HTML 抓取，支持增量去重与三级降级策略。

**三级 Fetcher 自动降级**:

| Tier | 引擎 | 适用场景 |
|------|------|----------|
| 1 | `curl_cffi` | TLS 指纹伪装，绕过基础 Bot 检测 |
| 2 | `requests` (禁 SSL 验证) | curl_cffi 失败时降级 |
| 3 | `Playwright` (无头浏览器) | 需要 JS 渲染或复杂反爬时 |

**功能**:
- URL MD5 哈希去重: `url_hash(normalize_url(url))` → 12 位 MD5
- HTML → Markdown 自动提取 (`trafilatura`)，失败则保留原始 HTML
- 进度文件 `_progress.json` 支持断点续传

**Ticket 示例**:
```json
{
  "action": "scrape_web",
  "params": {"url": "https://example.com/page", "method": "fetcher", "force": false}
}
```

---

### 4.4 旧版 policy_scraping 行为摘要

**定义**: 面向政府网站的政策文档专用抓取器，当前由 `scrape` 的 `policy` profile 执行。

**流程**:
1. URL 哈希去重检查
2. 若 URL 含 `.pdf` 或 `/download/` → 流式下载为 `{hash}.pdf`
3. 否则三级 Fetcher 获取 HTML → trafilatura 提取 Markdown
4. 对 Markdown 检查政策关键词 ("政策/通知/公告/采购/医保" 等)
5. 通过 → `{hash}.md`；未通过 → `{hash}.html` 标记为 `html_unvalidated`，并返回 failed 以提示人工复核

**Ticket 示例**:
```json
{
  "action": "scrape_policy",
  "params": {"url": "https://www.nhsa.gov.cn/art/2024/1/1/art_14_12345.html"}
}
```

---

### 4.5 pdf_extraction — PDF 结构化提取

**功能**:
- 逐页文本提取 (`pdfplumber`)，输出带 `--- Page N ---` 分隔的纯文本
- 自动统计各页表格数量
- ProSpec 扩展场景下可切换 Vision-LLM 轨道

**Ticket 示例**:
```json
{"action": "parse_pdf", "params": {"file_path": "data/raw_policies/f3e2d1c0b9a8.pdf"}}
```

---

### 4.6 its_analysis — 中断时间序列分析

**模型**: `Y = β₀ + β₁·T + β₂·X + β₃·(T·X) + ε`
- β₂ = 干预即时水平变化 (level change)
- β₃ = 干预后趋势变化 (slope change)

**输出**: 回归系数、P 值、置信区间、R²

**CSV 输入格式**:
```csv
time,outcome,intervention
1,105.2,0
2,103.8,0
...
12,98.5,1
13,85.2,1
```

**Ticket 示例**:
```json
{"action": "run_its_analysis", "params": {"csv_path": "data/parsed/panel_data.csv", "intervention": "2019-01"}}
```

**结果解读**: `intervention = -12.45` 表示政策实施后价格即时下降 12.45 个单位; `time_after = -1.23` 表示政策后每期额外下降 1.23。

---

### 4.7 deep_research — 深度文献研究

**流程**:

| 阶段 | 行为 | 是否暂停 |
|------|------|----------|
| Phase 1 | 需求澄清: 确认研究范围与关键术语 | ⛔ 等用户确认 |
| Phase 2 | 研究计划: 拆分 3-5 个子主题 | ⛔ 等用户批准 |
| Phase 3 | 每主题强制 2 轮检索，整合文献证据 | 自动执行 |
| Phase 4 | 汇总为学术叙事报告 | ⛔ 等用户审阅 |

**特性**: 	7 级证据分级 (系统综述 [HIGH] → 媒体/博客 [SPECULATIVE]) + APA 7th 格式

---

### 4.8 doc_processing — 多格式文档处理

| 格式 | 读 | 写 | 引擎 |
|------|----|----|------|
| CSV | DataFrame | DictWriter | pandas |
| JSON | dict/list | indent=2 | json (ensure_ascii=False) |
| XLSX | 多 sheet | — | openpyxl + pandas |
| PDF | text + tables | — | pdfplumber / PyMuPDF |
| DOCX | 段落 + 表格 | — | python-docx |
| HTML | 文本提取 | — | BeautifulSoup + lxml |
| TXT/MD | 纯文本 | 纯文本 | 内置 open() |

**安全约束**: 所有路径经 `DataStorage._secure_path()` 过滤，仅允许写入 `data/` 目录。

---

### 4.9 nano_spec — 轻量任务规格书

适用于 3 步以内的简单任务，生成 4 文件套件:

| 文件 | 职责 |
|------|------|
| `README.md` | 上下文 (背景、目标、范围) |
| `todo.md` | 计划 (任务列表、验收标准) |
| `doc.md` | 产出 (技术细节、决策记录) |
| `log.md` | 日志 (每日进展、阻塞、经验) |

**与 ProSpec 的区别**: nano_spec 无 Evaluator、无 harness.json、无 Circuit Breaker。正式研究用 ProSpec。

---

### 4.10 chrome_cdp_bridge — Chrome 远程调试桥接

通过 Chrome DevTools Protocol 连接浏览器实例:

| 模式 | 方式 | 适用场景 |
|------|------|----------|
| MCP chrome-devtools | Agent 直调 snapshot/click/fill | 交互式表单 |
| Playwright CDP | `connect_over_cdp("http://127.0.0.1:9222")` | Python 脚本批量 |
| scrapling real_chrome | 复用本地 Chrome 真实会话 | 需登录态的站点 |

---

### 4.11 self_iteration — 管线自愈

| 故障类型 | 信号 | 自动修复 |
|----------|------|----------|
| 爬虫被封 | HTTP 403 / Cloudflare | ⚠️ 切换 UA / 降级 Fetcher |
| DOM 结构变更 | 字段提取为空 | ❌ 需人工介入 |
| PDF 无文字 | extract_text() 为空 | ⚠️ 切换 Vision-LLM 轨道 |
| CSV 列不匹配 | 列数 ≠ 预期 | ⚠️ 模糊列名匹配 |
| 编码错误 | UnicodeDecodeError | ✅ chardet 自动检测 |

---

### 4.12 omni_channel — 全渠道广播

| 渠道 | 格式 | 限制 | 特殊处理 |
|------|------|------|----------|
| Telegram | MarkdownV2 | 4096 字符/消息 | 超长自动分片; 智能转义 (保留 `[text](url)` 链接) |
| 飞书 | 交互卡片 (JSON) | 标题 ≤128 字符 | 红色头 (含🚨) / 蓝色头 (常规) |
| 小红书 | 纯文本草稿 | 500-1000 字符 | **仅保存草稿**, 人工审核后发布 |

---

### 4.13 prospec — Harness 驱动研究协议

详见 [§5 ProSpec 命令与流程](#5-prospec-命令与流程)。

---

## 5. ProSpec 命令与流程

### 5.1 命令一览

| 命令 | 说明 |
|------|------|
| `prospec create "<问题>"` | Planner 匹配 Expert → 生成 spec + harness |
| `prospec resume` | Generator 启动仪式 → 推进下一个 Stage |
| `prospec status` | 读取 harness.json → 展示进度仪表盘 |
| `prospec eval` | 手动触发 Evaluator 子代理 |
| `prospec --lite "<任务>"` | 降级为 nano_spec 轻量模式 |

### 5.2 三 Agent 权限矩阵

| 角色 | 可写字段 | 禁止操作 |
|------|---------|----------|
| **Planner** | 创建 spec.md + harness.json + 项目目录 | 不可执行 Stage |
| **Generator** | `status` (pending→in_progress→review), `sprint_contract` | **不可**写 `passes`; **不可**重置 `retry_count` |
| **Evaluator** | `passes` (false→true), `eval_score` | **不可**在主对话中运行 (必须 subagent 隔离) |
| **System** | `retry_count` (自增), `status` (→blocked_needs_human) | — |

### 5.3 Generator Session 启动 Checklist

收到 `prospec resume` 时，按序执行：

1. 读 `harness.json` → 定位当前 Stage
2. 读 `handoff.md` → 恢复上下文
3. 检查熔断 → 若任何 Stage 为 `blocked_needs_human` → 通知用户并停止
4. 撰写/复查 Sprint Contract
5. 执行当前 Stage 的工具调用

### 5.4 Stage 完成后必做序列

```
git commit → 更新 harness.json (status→review) → 写 handoff.md → 追加 log.md → 触发 Evaluator
```

### 5.5 Evaluator 四维评分标准

| 维度 | 权重 | 检查项 |
|------|------|--------|
| data_integrity | 30% | 覆盖率 >85%, 缺失 <5%, 可溯源 |
| methodological_rigor | 30% | 假设检验完整, P 值/CI 齐全, 敏感性分析 |
| reproducibility | 20% | 代码可运行, 参数有文档 |
| output_quality | 20% | 结构完整, APA 格式, 图表 ≥300 DPI |

**加权总分 ≥ 70 → PASS**; 否则 FAIL。

### 5.6 核心机制

- **Sprint Contract**: Generator 撰写合同 → 执行 → Evaluator 同时评审合同质量与产出质量
- **Circuit Breaker**: `retry_count >= max_retries` → 状态置为 `blocked_needs_human` → `OmniNotifier.escalate()` 推送 Telegram + 飞书 → 停止执行
- **Dehydration**: 大文件 (CSV 百万行) 传 `data_profile.json` (统计摘要) 而非全量
- **Golden Master**: 30% 概率在 ITS 建模阶段篡改 P 值，测试 Evaluator 是否真的在验证数据

### 5.7 harness.json 状态机

```
pending → in_progress → review → done
                          ↓
                        failed → (retry) → in_progress
                          ↓
                  blocked_needs_human (熔断)
```

### 5.8 项目文件结构

```
projects/{project-slug}/
├── spec.md          # 研究规格书
├── harness.json     # 阶段状态机 (进度/重试/评分)
├── handoff.md       # 跨 Session 交接备忘
├── log.md           # 执行日志
└── data/            # 各阶段产出文件
```

---

## 6. Expert 体系

### 6.1 已注册 Expert

| Expert ID | 方法论 | 阶段数 | 适用研究类型 |
|-----------|--------|--------|-------------|
| `IEVBP` | ITS 分段回归 | 7 | 带量采购政策效果评价 |
| `COMPARATIVE_POLICY` | 政策工具编码 + 内容分析 | 6 | 跨国/跨地区政策比较 |
| `HE_EVAL` | 决策树/Markov + BIA + PSA | 7 | 卫生经济学评价 |
| `INDUSTRY_DATA` | 多源数据整合 + 描述统计 | 6 | 行业数据量化分析 |
| `QUALITATIVE` | 扎根理论 + 主题分析 | 6 | 质性研究 |
| `SIMULATION` | 博弈论 / 系统动力学 | 6 | 政策机制仿真 |
| `STAKEHOLDER` | 权力-利益矩阵 + 网络分析 | 5 | 利益相关方分析 |

### 6.2 IEVBP 管线详解 (主力 Expert)

```
S1_LITERATURE   ⛔ 文献综述与假设构建
  ↓
S2_DATA_ACQUISITION  🔄 数据采集 (爬取政策/价格/用量)
  ↓
S3_PARSING      🔄 政策要素结构化提取
  ↓
S4_CLEANING     🔄 数据清洗与面板构建
  ↓
S5_ITS_MODELING ⛔ ITS 回归建模 (含 Golden Master)
  ↓
S6_VISUALIZATION 🔄 可视化 (ITS 图 + 效应分解 + 敏感性)
  ↓
S7_REPORT       ⛔ 终稿撰写
```

⛔ = 需用户审批 (gate_type: user_approval)  
🔄 = 自动推进 (gate_type: auto_advance)

### 6.3 添加新 Expert

1. 在 `.agents/skills/prospec/experts/` 下创建目录
2. 编写 `EXPERT.md` (研究路径定义)
3. 编写 `pipeline.json` (阶段配置: deliverables, gate_type, max_retries, depends_on)
4. 编写 `criteria.json` (Evaluator 评分标准)
5. 在 `experts/INDEX.md` 注册

---

## 7. 渠道集成

### 7.1 Telegram 对话引擎 (v4.0 新增)

**入口**: `src/telegram_bot.py` → `run_telegram.py`

**支持的命令**:

| 命令 | Action | 说明 |
|------|--------|------|
| `/start`, `/help` | `_welcome` | 显示欢迎消息和能力列表 |
| `/status` | `self_check` | 系统健康检查 |
| `/new` | `_new_session` | 重置会话 (当前为无状态模式) |
| `/skills`, `/tools` | `_list_skills` | 列出所有注册 Tool |
| `/scrape <url>` | `scrape` | 自动 profile 抓取 URL |
| `/parse <path>` | `parse_pdf` | 解析 PDF 文件 |
| `/its <csv>` | `run_its_analysis` | 运行 ITS 回归 |
| `/broadcast <text>` | `broadcast_findings` | 全渠道广播 |
| `/prospec` | `prospec_status` | 查看 ProSpec 进度 |
| `/kairos` | `trigger_kairos_dream` | 触发记忆整理 |

**自然语言理解**: 当斜杠命令未匹配时，按以下优先级处理：
1. 正则模式匹配 (12 个中英文意图模式)
2. LLM 意图分类 (若 LLM 可用)
3. 返回帮助提示

**流式回复**: 使用 `editMessageText` 实现打字机效果：
- 思考过程展示 (Thinking delta，带旋转 emoji)
- 工具执行状态实时刷新 (`🔧 正在执行` → `✅ 完成` / `❌ 失败`)
- 最终结果在同一条消息内原地更新 (无双消息问题)

### 7.2 Telegram 推送 (Connector)

- **Bot**: 由 `TG_BOT100_TOKEN` 指定（你自己创建的 Telegram Bot）
- **格式**: MarkdownV2 (智能转义: 保留 `[text](url)` 链接格式，自动 escape 其余特殊字符)
- **限制**: 单条 ≤4096 字符，超长自动分片
- **重试**: 3 次重试 + rate limit 回退

### 7.3 飞书

- **协议**: Lark Open API Webhook
- **格式**: 交互式卡片 (header + markdown elements)
- **配置**: `FEISHU_WEBHOOK`

### 7.4 小红书

- **模式**: 仅草稿 (Draft-only, 不自动发布)
- **输出**: `data/xhs_drafts/draft_{timestamp}.json`
- **原因**: 自动发布违反 XHS ToS，存在封号风险

### 7.5 OmniNotifier (Circuit Breaker 紧急通知)

`src/connectors.py` 中的 `OmniNotifier.escalate()` 同时推送 Telegram + 飞书：
```
🚨 ProSpec Circuit Breaker: Stage [S2] 在第 3 次重试后持续 FAIL。
原因: 爬虫遇到不可解的 Cloudflare 验证码，已暂停执行。
```

---

## 8. CLI 参考

`bot100` 是一个 Bash 脚本 (`chmod +x bot100`)，安装后可全局使用：

```bash
ln -sf "$(pwd)/bot100" /usr/local/bin/bot100
```

| 命令 | 说明 |
|------|------|
| `bot100 start` | 前台启动 Telegram 引擎 |
| `bot100 start -d` | 后台守护进程启动 |
| `bot100 stop` | 停止守护进程 (SIGTERM → SIGKILL 兜底) |
| `bot100 restart` | 重启守护进程 |
| `bot100 status` | 显示进程状态、Provider 配置、最新日志 |
| `bot100 logs [N\|-f]` | 查看最近 N 行日志，`-f` 实时跟踪 |
| `bot100 config` | 打印 LLM 多 Provider 配置 (模型名/流式/Thinking) |
| `bot100 doctor` | 健康检查 (Python、依赖、.env、Token、Runtime import) |
| `bot100 mcp` | 启动 MCP Server (stdio transport) |
| `bot100 queue status` | 查看 SQLite 事件队列深度 |
| `bot100 queue enqueue <action> [params]` | 手动提交任务到事件队列 |
| `bot100 help` | 帮助信息 |

---

## 9. 配置参考

### 9.1 核心配置文件

| 文件 | 用途 | 安全等级 |
|------|------|----------|
| `CLAUDE.md` | P0 约束 + ProSpec 调度 + LLM 配置架构 | 🟢 可提交 |
| `.env` | API Keys + `ACTIVE_LLM_PROVIDER` 开关 | 🔴 机密 (.gitignore) |
| `llm_config.json` | LLM 模型名、Base URL、温度、流式、Thinking | 🟢 可提交 |
| `config/context_manifest.json` | 三层上下文路由规则 | 🟢 可提交 |
| `BOT_MANIFEST.json` | Bot 元信息 (id, capabilities, dependencies) | 🟢 可提交 |

### 9.2 LLM 双文件配置

采用密钥与模型参数分离设计：

**`.env`** — 机密:
```bash
ACTIVE_LLM_PROVIDER=SILICONFLOW
SILICONFLOW_API_KEY=sk-xxx
DEEPSEEK_API_KEY=sk-xxx
# ... 其余 Provider
```

**`llm_config.json`** — 模型参数 (可提交):
```json
{
  "providers": [
    {
      "tag": "SILICONFLOW",
      "api_key": "$env:SILICONFLOW_API_KEY",
      "base_url": "https://api.siliconflow.cn/v1",
      "model": "Pro/zai-org/GLM-5",
      "api_type": "openai",
      "stream": true,
      "thinking": {"enabled": false}
    }
  ],
  "priority": ["SILICONFLOW", "DEEPSEEK", "OPENAI", "ANTHROPIC", "GEMINI", "MINIMAX", "ZHIPU"],
  "max_turns": 5
}
```

**切换模型**: 修改 `.env` 中的 `ACTIVE_LLM_PROVIDER=<TAG>` 即可。

**新增模型**: 在 `llm_config.json` 的 `providers[]` 添加对象 + `.env` 添加 Key，无需改 Python 代码。

### 9.3 目录结构

```
BOT100/
├── CLAUDE.md                              # P0 + ProSpec + LLM 配置
├── IDENTITY.md, SOUL.md, USER.md, TOOLS.md  # 身份层
├── USAGE.md                               # 本文件
├── BOT_MANIFEST.json                      # Bot 元信息
├── bot100                                 # CLI 入口 (bash)
├── .env                                   # 机密 (API Keys)
├── llm_config.json                        # LLM 多 Provider 配置
├── config/context_manifest.json           # ContextRouter 路由规则
├── src/services/worker_daemon.py          # v4.0 Event-Driven Daemon
├── run_telegram.py                        # Telegram Bot 入口
├── run_mcp.py                             # MCP Server 入口
├── ticket_consumer_base.py                # [Legacy] 文件队列基类
├── src/
│   ├── tools_io.py                        # 安全文件 I/O (DataStorage)
│   ├── connectors.py                      # Telegram / 飞书 / 小红书 / OmniNotifier
│   ├── context_router.py                  # 三层上下文路由 + CJK Token 估算
│   ├── event_queue.py                     # SQLite WAL 事件队列 + FileBridge
│   ├── mcp_server.py                      # MCP Server (JSON-RPC stdio)
│   ├── telegram_bot.py                    # Telegram 对话引擎
│   └── harness/                           # 双执行器运行时
│       ├── runtime.py                     # HarnessRuntime (execute + execute_stream)
│       ├── executors.py                   # RuleBased + LLMDriven + ActionClassifier
│       ├── llm_provider.py                # 多 Provider 注册表 + Fallback 引擎
│       ├── integration.py                 # 组装工厂 (build_runtime)
│       ├── session_store.py               # Session 追踪 (含自动清理)
│       ├── models.py                      # 数据模型 (TurnContext, HarnessResponse, ...)
│       ├── registry.py                    # ToolRegistry
│       └── tools/                         # BaseTool 实现
│           ├── scrape.py                  # 统一抓取工具 (profile=auto|policy|web)
│           ├── scrape_policy.py           # 兼容别名 (profile=policy)
│           ├── scrape_web.py              # 兼容别名 (profile=web)
│           ├── incremental_scraper.py     # 增量抓取基础设施 (URL 去重/Checkpoint)
│           ├── parse_pdf.py               # PDF 提取
│           ├── run_its.py                 # ITS 回归
│           ├── broadcast.py               # 全渠道广播
│           ├── escalate.py                # 熔断升级
│           ├── self_check.py              # 系统自检
│           ├── read_file.py               # 安全文件读取
│           ├── prospec_status.py          # ProSpec 状态
│           └── kairos_dream.py            # 记忆触发
├── .agents/skills/                        # 11 个技能定义
│   └── prospec/                           # 核心研究 Harness
│       ├── protocol/PROSPEC.md
│       ├── protocol/templates/
│       └── experts/                       # 7 个 Expert
├── scripts/                               # Tier 1 脚本
├── memory/                                # MECE 5-category 记忆系统
├── data/                                  # 数据存储
│   ├── queue.db                           # SQLite WAL 事件队列
│   ├── sessions/                          # Session traces (含 _archive/)
│   ├── raw_policies/                      # 爬取的政策原文
│   ├── parsed/                            # 解析后的文本
│   ├── reports/                           # ITS 回归报告
│   ├── scraped_pages/                     # 通用爬取缓存
│   └── xhs_drafts/                        # 小红书草稿
├── logs/                                  # 运行日志 (bot100_YYYYMMDD.log)
├── tasks/                                 # 任务追踪
├── reference_code/                        # 参考代码 (非运行时)
└── requirements.txt                       # Python 依赖
```

### 9.4 Memory 系统

```
memory/
├── INDEX.md                 # MECE 导航图
├── 0_daily_logs/            # 每日运行记录
├── 1_core_knowledge/        # 方法论 (ITS, 政策分析框架)
├── 2_projects/              # 按项目归档
├── 3_methods_tools/         # 操作手册 (抓取模式, API 文档)
├── 4_entities/              # 参考实体 (政策来源站点)
├── 5_preferences/           # 用户偏好 + 自我改进
├── learnings/
│   ├── ERRORS.md            # 错误日志 (尾部 20 行注入上下文)
│   └── LEARNINGS.md         # 经验积累 (尾部 50 行注入上下文)
└── archive/                 # 历史快照
```

### 9.5 跨平台注意事项

| 项目 | macOS / Linux | Windows |
|------|---------------|---------|
| 事件队列 | `data/queue.db` (SQLite WAL) | 同左 |
| Legacy 兼容 | `/tmp/BOT100_Tasks/` | `%TEMP%\BOT100_Tasks\` |
| venv Python | `venv/bin/python3` | `venv\Scripts\python.exe` |
| 信号处理 | SIGTERM + SIGINT | 仅 SIGINT |
| 自定义队列 | `export BOT100_QUEUE_DIR=/path` | `set BOT100_QUEUE_DIR=C:\path` |

所有路径处理使用 `os.path.join()` + `platform.system()` 自动适配。

---

## 10. v4.0 Bug 修复清单

| # | 优先级 | Bug | 文件 | 修复内容 | 验证 |
|---|--------|-----|------|----------|------|
| 1 | P0 | LLM executor 不传 context | `executors.py` | 新增 `_build_tool_context()`, 两处 `tool.execute(tool_input)` → `tool.execute(tool_input, tool_context)` | import + 语法 OK |
| 2 | P0 | approve 工具静默吞掉 | `executors.py` | 错误信息从 generic → actionable: 告知 LLM "需要手动审批, 请用其他工具或通知用户" | 两处 (run + run_stream) |
| 3 | P1 | Schema `required` 在属性内 | `executors.py` | 新增 `_normalize_schema()`: 从扁平格式提取 `required` 数组, 清除属性内的 required/default | 单元测试通过 |
| 4 | P1 | 流式回复双消息 | `telegram_bot.py` | `_stream_reply` 返回 `(msg_id, response)`, `_execute_and_reply` 用 `editMessageText` 合并到同一条消息 | 语法 + 类型 OK |
| 5 | P2 | Session 无清理 | `session_store.py` | 新增 `_cleanup_old_sessions()`: MAX_SESSIONS=500 + MAX_AGE=7天, 超出的移入 `_archive/` | 510 → 6 active + 504 archived |
| 6 | P2 | 中文 Token 估算偏差 | `context_router.py` | 新增 `_estimate_tokens()`: CJK ≈ 1.5 tok/char, ASCII ≈ 0.25 tok/char, 二分截断 | hello=1, 你好=3, 混合=4 |
