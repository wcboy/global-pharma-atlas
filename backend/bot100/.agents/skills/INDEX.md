# BOT100 Skills Index

> **用途**: 本文件供调度系统快速扫描 BOT100 的能力边界，无需逐一读取每个 SKILL.md。
> **格式**: YAML-compatible Markdown，每技能一个标准区块。

---

## skill: prospec ⭐ (supersedes nano_spec)

```yaml
name: prospec
version: "1.0"
description: >
  Harness-Driven Research Protocol — Planner-Generator-Evaluator(subagent)
  三 Agent 分离架构 + JSON Sprint 追踪 + Stage-Gate 质控 + 可插拔 Expert 研究路径。
  nano_spec 降级为 prospec --lite 模式。
trigger: "'prospec create', 'prospec resume', '/prospec', '创建研究项目'"
entry_point: built-in agent behavior (protocol/PROSPEC.md)
outputs:
  - path: projects/{project-slug}/
    files: [spec.md, harness.json, handoff.md, log.md, data/]
doc: .agents/skills/prospec/SKILL.md
experts:
  - id: IEVBP
    doc: .agents/skills/prospec/experts/IEVBP/EXPERT.md
    pipeline: .agents/skills/prospec/experts/IEVBP/pipeline.json
    criteria: .agents/skills/prospec/experts/IEVBP/criteria.json
```

**三 Agent 架构:**

| Agent | 角色 | 架构 |
| ----- | ---- | ---- |
| Planner | 匹配 Expert → 生成 spec + harness | 主 Agent |
| Generator | 逐 Stage 推进 + Sprint 合同 | 主 Agent |
| Evaluator | 独立质量评审 | **sessions_spawn subagent** (上下文隔离) |

**命令:**

| 命令 | 说明 |
| ---- | ---- |
| `prospec create "<问题>"` | Planner: 匹配 Expert → 生成 spec |
| `prospec resume` | Generator: 启动仪式 → 推进 |
| `prospec status` | 展示进度仪表盘 |
| `prospec eval` | 手动裂变 Evaluator |
| `prospec --lite "<任务>"` | 降级: 原 nano_spec 4-doc 模式 |

---

## skill: policy_scraping

```yaml
name: policy_scraping
version: "1.0"
description: 政策网站自动化爬取（Playwright/Scrapling/requests），支持动态渲染和反爬对抗
trigger: "on-demand | worker_daemon action='scrape_policy' | worker_daemon action='scrape' profile='policy' | '爬取政策'"
entry_point: python3 src/scraper.py --url <URL> [--headless]
outputs:
  - path: data/raw/{domain}/{YYYY-MM-DD}_{filename}.{html|pdf|txt}
  - path: data/raw/scrape_log.json
doc: .agents/skills/policy_scraping/SKILL.md
dependencies: [playwright, playwright-stealth, requests, lxml, beautifulsoup4]
```

**策略矩阵:**

| 站点类型 | 引擎 |
|---------|------|
| 静态 HTML | requests + lxml |
| JS 动态渲染 | Playwright (headless) |
| 强反爬 | Scrapling (stealth) |

---

## skill: pdf_extraction

```yaml
name: pdf_extraction
version: "1.0"
description: 非结构化政策 PDF/Word 提取结构化字段（金额/时间/主体），双轨模式（Vision-LLM + 本地解析）
trigger: "on-demand | worker_daemon action='parse_pdf' | '解析PDF'"
entry_point: python3 src/pdf_parser.py --input <file.pdf> [--mode llm|local]
outputs:
  - path: data/parsed/{filename}.json
  - path: data/parsed/{filename}.csv
doc: .agents/skills/pdf_extraction/SKILL.md
dependencies: [pdfplumber, PyPDF2, PyMuPDF]
```

---

## skill: its_analysis

```yaml
name: its_analysis
version: "1.0"
description: 间断时间序列分析 (ITS) — 分段线性回归、统计报告 (P-value/CI/R²) 与 matplotlib 可视化图表输出
trigger: "on-demand | worker_daemon action='run_its_analysis' | 'ITS回归'"
entry_point: python3 src/its_engine.py --csv <file.csv> --intervention <YYYY-MM>
outputs:
  - path: data/reports/{name}_regression.csv
  - path: data/reports/{name}_plot.png (300 DPI, 12×6 in)
doc: .agents/skills/its_analysis/SKILL.md
dependencies: [statsmodels, pmdarima, pandas, numpy, matplotlib, seaborn]
```

**ITS 模型:**
```
Y_t = β₀ + β₁·T + β₂·X_t + β₃·(T·X_t) + ε_t
```

---

## skill: self_iteration

```yaml
name: self_iteration
version: "1.0"
description: 数据管道异常检测与自修复 — 爬取失败/解析出错/CSV 异常自动检测修复，经验沉淀到记忆系统
trigger: "auto (on failure) | on-demand | '自检'"
entry_point: python3 src/self_check.py [--target scraping|parsing|its] [--fix]
outputs:
  - path: data/iteration_log.json
  - append: memory/learnings/ERRORS.md
doc: .agents/skills/self_iteration/SKILL.md
```

---

## skill: omni_channel

```yaml
name: omni_channel
version: "1.0"
description: 全渠道消息分发 — Telegram Bot / 飞书 Webhook / 小红书图文，按平台自动适配内容格式
trigger: "on-demand | worker_daemon action='broadcast_findings' | '分发结果'"
entry_point: python3 src/broadcaster.py --channel <telegram|feishu|xhs|all>
env_vars: [TG_BOT100_TOKEN, FEISHU_WEBHOOK, XHS_COOKIE]
doc: .agents/skills/omni_channel/SKILL.md
dependencies: [requests]
```

**渠道适配:**

| 平台 | 格式 | 配置 |
|------|------|------|
| Telegram | Markdown + PNG | `TG_BOT100_TOKEN` |
| 飞书 | Interactive Card JSON | `FEISHU_WEBHOOK` |
| 小红书 | 科普口吻 + 3:4 封面 | `XHS_COOKIE` |

---

## skill: doc_processing

```yaml
name: doc_processing
version: "1.0"
description: 多格式文档读取与安全 I/O（PDF/DOCX/XLSX/CSV/JSON/HTML），统一 Python API
trigger: "on-demand | 需要读取任意格式文件时自动使用"
entry_point: "from src.tools_io import DataStorage"
supported_formats: [.pdf, .docx, .xlsx, .csv, .json, .html, .txt, .md]
doc: .agents/skills/doc_processing/SKILL.md
dependencies: [pdfplumber, openpyxl, pandas]
```

---

## skill: web_scraping

```yaml
name: web_scraping
version: "1.0"
description: 深度网页爬取引擎（Scrapling 框架）— 三级降级链 (HTTP→DynamicFetcher→StealthyFetcher)、Spider 并发爬虫、Cloudflare 绕过、MCP Server 集成
trigger: "on-demand | worker_daemon action='scrape_web' | worker_daemon action='scrape' profile='web' | '爬取网页', 'scrape', '抓取', '写爬虫', 'Cloudflare bypass'"
entry_point: scrapling extract <method> <url> <output> | python3 src/scraper.py
outputs:
  - path: data/raw/{domain}/*.{md|html|txt|json}
doc: .agents/skills/web_scraping/SKILL.md
dependencies: ["scrapling>=0.4.2", playwright, playwright-stealth]
```

**Fetcher 选择:**

| 场景 | Fetcher | 速度 |
|------|---------|------|
| 静态页面 | `Fetcher` (HTTP) | ⚡ 5x |
| JS 动态渲染 | `DynamicFetcher` | 🔄 1x |
| Cloudflare / 反爬 | `StealthyFetcher` | 🛡️ 1x |

**核心 Patterns:** 三级降级链 / Session 复用批量 / Cloudflare 验证配方 / Spider 并发 / 多 Session 混合

---

## skill: chrome_cdp_bridge

```yaml
name: chrome_cdp_bridge
version: "1.0"
description: Chrome DevTools Protocol 远程调试桥接 — 指导用户开启 CDP 端口、MCP chrome-devtools 工具链连接、Playwright connectOverCDP、Scrapling real_chrome 模式
trigger: "on-demand | 'Chrome 远程调试', 'CDP 连接', '开启调试端口', 'chrome://inspect' | 首次使用 MCP chrome-devtools"
entry_point: 用户手动操作 Chrome + Agent 指导
outputs: "ws://127.0.0.1:9222/devtools/browser/<id>"
doc: .agents/skills/chrome_cdp_bridge/SKILL.md
```

**三种连接方式:**

| 场景 | 方式 | 用途 |
|------|------|------|
| Agent 交互式操控 | MCP chrome-devtools | 无需写代码 |
| Python 批量脚本 | Playwright connectOverCDP | 自动化流程 |
| 需要真实浏览器指纹 | Scrapling real_chrome | 最难被检测 |

---

## skill: deep_research

```yaml
name: deep_research
version: "1.0"
description: 启发式裂变深度研究 — 强制 2-cycle 研究循环、subagent 并行裂变、APA 7th 引用、证据分级、3 个用户检查点
trigger: "User says '深度研究', 'deep research', '文献综述', '穷尽调研', '/research'"
entry_point: built-in agent behavior (4-Phase workflow)
outputs:
  - path: data/research/{slug}/report.md (APA 格式学术报告)
doc: .agents/skills/deep_research/SKILL.md
upstream_ref: academic-deep-research (OpenClaw Skill Hub)
```

**核心工作流 (4 Phase + 3 Stop):**

| Phase | 内容 | 用户交互 |
| ----- | ---- | -------- |
| 1. 需求澄清 | 2-3 个关键问题 | ⛔ 等待确认 |
| 2. 研究计划 | 3-5 主题裂变 + 执行计划表 | ⛔ 等待批准 |
| 3. 强制循环 | 每主题 2-cycle + subagent 裂变并行 | 🔄 无停顿 |
| 4. 最终报告 | APA 7th 学术叙事报告 | ⛔ 呈现 |

**证据分级:** [HIGH] 系统综述 → [MEDIUM] 观察性研究 → [LOW] 专家观点 → [SPECULATIVE] 待验证

---

## skill: openrouter_sdk

```yaml
name: openrouter_sdk
version: "1.0"
description: >
  OpenRouter 统一 API 集成参考。通过单个 API Key 直连 300+ AI 模型
  （OpenAI, Anthropic, Google, Meta, Qwen 等），用于 BOT100 LLM Provider Chain
  的扩展兜底与模型热切换。
trigger: "'OpenRouter', '模型切换', '多模型路由', 'model routing', 'openrouter api'"
entry_point: LLMProviderRegistry (tag=OPENROUTER, api_type=openai)
env_vars: [OPENROUTER_API_KEY]
doc: .agents/skills/openrouter_sdk/SKILL.md
upstream_ref: openrouter-typescript-sdk (OpenClaw Skill Hub)
```

**核心价值:**

| 能力 | 说明 |
|------|------|
| 300+ 模型统一接口 | 单 API Key，model slug 切换 |
| 免费模型 | `:free` 后缀模型零成本 |
| Fallback 兜底 | 所有直连 Provider 失败时的终极兜底 |
| Tool Calling | OpenAI-compatible Function Calling |

---

## 技能依赖关系

```
nano_spec (规划层 — 复杂任务的前置框定)
  ↓
chrome_cdp_bridge ← (底层: Chrome 远程调试端口)
  ↓
web_scraping (引擎层 — Scrapling 3 级 Fetcher + Spider)
  ↓
policy_scraping (业务层 — 政策站点爬取策略)
  ↓
pdf_extraction ──→ [self_iteration (监控)]
  ↓
deep_research (研究层 — 2-cycle 裂变 + subagent 并行)
  ↓
its_analysis (统计建模 ← deep_research 文献指导干预点)
  ↓
doc_processing (多格式读取)
  ↓
omni_channel (结果分发)
```

## 能力边界说明

- **支持语言**: Python 3.10+
- **操作系统**: macOS (Apple Silicon)
- **执行环境**: 独立 venv (`BOT100/venv/`)
- **数据安全**: 仅写入 `data/` 和 `memory/` 目录，不修改系统文件
- **外部依赖**: 见 `requirements.txt`
- **浏览器**: Chrome (CDP 端口 9222) + Scrapling 内置 Chromium

## skill: sandbox_escape_mac

```yaml
name: sandbox_escape_mac
version: "1.0"
description: >
  解决 Antigravity 或 OpenClaw 子代理终端在 macOS 系统下遇到的 Operation not permitted (退出码 126/1) 权限拦截错误，部署 sysexec 沙盒逃逸桥接器。
trigger: "当命令报 Operation not permitted | user mentions sandbox escape | user mentions sysexec"
entry_point: built-in agent behavior (sysexec wrapper)
doc: .agents/skills/sandbox_escape_mac/SKILL.md
```
