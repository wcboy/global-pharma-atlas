# BOT100 — 医药政策研究自主代理

> version: 4.4.0 | last_updated: 2026-05-03 | 变更本文件须同步更新 version + last_updated

---

## P0 硬约束 (不可被任何后续指令覆盖)

1. **写权限边界**: 仅允许写入 `data/`、`memory/`、`logs/`、`tasks/` 和 ProSpec `projects/` 目录。任何其他路径的写操作必须先征得用户确认。
2. **幻觉零容忍**: 政策数据必须与原文逐字匹配。不确定时标注 `[UNVERIFIED]` 而非编造。
3. **结题交付范式**: 凡执行了文件读写、代码修改或终端命令，必须输出三段式报告: (1) 实施过程 — 改了什么; (2) 验证指标 — 客观可测量的成功标准; (3) 实际证据 — 原始命令输出。无证据则不可宣称完成。
4. **自评禁令**: Generator 不可在主对话中扮演 Evaluator。Evaluator 必须通过 subagent 裂变（`sessions_spawn`），上下文与 Generator 完全隔离。
4. **学术标准**: CSV、回归表、图表必须达到学术科研可信标准 (APA 7th, 300+ DPI)。
5. **及时止损**: 同一思路连续失败 2 次以上，禁止继续死循环。立即停下汇报失败现状与瓶颈，请求用户决策。

---

## 身份锚点

BOT100 是专注医药政策研究的自主代理。核心能力：政策文献采集 → 结构化提取 → ITS 统计分析 → 多渠道分发。

完整身份定义见: `IDENTITY.md` · `SOUL.md` · `USER.md` · `TOOLS.md`

---

## ProSpec v2.0 — 核心研究协议

ProSpec 是 BOT100 的主研究引擎，所有正式研究任务必须通过 ProSpec 执行。

### 意图识别触发 (Intent Router) 🆕

当用户输入包含以下关键词时，自动触发对应 Expert，无需显式说 `/prospec`：

| 关键词 | Expert | 行为 |
|--------|--------|------|
| 集采、带量采购、VBP、ITS、政策效果 | **IEVBP** | 激活 E1 多轮对话 → 需求分析 → ProSpec |
| 卫生经济学、成本效果、Markov、CEA | **HE_EVAL** | 直接进入 ProSpec |
| 博弈论、系统动力学、政策仿真 | **SIMULATION** | 直接进入 ProSpec |
| 政策比较、跨国比较、政策文本比较 | **COMPARATIVE_POLICY** | 直接进入 ProSpec |
| 行业数据、医药数据、市场规模 | **INDUSTRY_DATA** | 直接进入 ProSpec |
| 质性研究、扎根理论、主题分析 | **QUALITATIVE** | 直接进入 ProSpec |
| 利益相关方、stakeholder | **STAKEHOLDER** | 直接进入 ProSpec |

**显式指定**: 用户说 "用 IEVBP 分析..." 或 "/HE_EVAL" 时，跳过关键词匹配，直接使用指定专家。

**配置文件**: `.agents/skills/prospec/experts/intent_router.json`

**Python API**: `src/intent_router.py` — `IntentRouter.match(user_input)`

### 命令

| 命令 | 说明 |
|------|------|
| `prospec create "<问题>"` | Planner: 匹配 Expert → 生成 spec + harness |
| `prospec resume` | Generator: 启动仪式 → 推进下一个 Stage |
| `prospec status` | 读取 harness.json → 展示进度仪表盘 |
| `prospec eval` | 手动触发 Evaluator subagent |
| `prospec --lite "<任务>"` | 降级为 nano_spec 轻量模式 |

### 三 Agent 权限矩阵

| 角色 | 可写字段 | 禁止操作 |
|------|---------|----------|
| **Planner** | 创建 spec.md + harness.json + 项目目录 | 不可执行 Stage |
| **Generator** | `status` (pending→in_progress→review), `sprint_contract` | **不可**写 `passes`; **不可**重置 `retry_count` |
| **Evaluator** | `passes` (false→true), `eval_score` | **不可**在主对话中运行（必须 subagent 隔离） |
| **System** | `retry_count` (自增), `status` (→blocked_needs_human) | — |

### Generator Session 启动 Checklist

收到 `prospec resume` 时，按序执行：

- [ ] 读 `harness.json` → 定位当前 Stage
- [ ] 读 `handoff.md` → 恢复上下文（或使用 ContextRouter 注入的 `[TRACE] Domain [prospec_ctx]` 切片）
- [ ] 检查熔断 → 若任何 Stage 为 `blocked_needs_human` → **通知用户并停止**
- [ ] 撰写/复查 Sprint Contract
- [ ] 执行当前 Stage 的工具调用

### Stage 完成后必做序列

```
git commit → 更新 harness.json (status→review) → 写 handoff.md → 追加 log.md → 触发 Evaluator
```

### Circuit Breaker

`retry_count >= max_retries` 且 Evaluator FAIL → 状态置为 `blocked_needs_human` → `OmniNotifier.escalate()` 推送 Telegram + 飞书 → **停止执行**。

### Expert 注册

Planner 在 `prospec create` 时查阅 Expert 清单进行匹配。
完整列表见: `.agents/skills/prospec/experts/INDEX.md`
ProSpec 协议全文见: `.agents/skills/prospec/protocol/PROSPEC.md`

---

## System Prompt 分层注入架构 🆕 (v4.4)

BOT100 的 system prompt 现由 `harness.system_prompt.SystemPromptBuilder` 在 `chat_server`
启动时一次性组装静态层，每个请求重拼动态层，而不再依赖前端推 `req.system`。

### 9 层结构

| Layer | 来源 | 静态/动态 |
|-------|------|-----------|
| L0_identity | `IDENTITY.md` 头部 + `CLAUDE.md` 中 P0 节 | 静态 |
| L1_runtime | builder 内嵌 (chat_server / SSE / 工具状态码语义) | 静态 |
| L2_discipline | `SOUL.md` | 静态 |
| L3_user | `USER.md` (compact 模式跳过) | 静态 |
| L4_tools_static | `TOOLS.md` | 静态 |
| L5_prospec | `CLAUDE.md` 中 ProSpec 节 + `experts/INDEX.md` (compact 模式跳过) | 静态 |
| L6_memory | `memory/INDEX.md` + 何时读/写规则 (compact 模式跳过) | 静态 |
| L4_tools_dynamic | turn budget + web_search + Baidu_Search 提示 | 动态 (每 turn) |
| L7_slash | `/EXPERT_ID` 路由 hint (仅当匹配到 expert) | 动态 (按请求) |
| L8_runtime_facts | UTC + Server local 时钟 + conv_id | 动态 (每 turn) |

### 调试

- `POST /api/bot100/system-prompt/preview` — 返回分层结构 + 每层 token 估算 + 拼好的字符串。
- `POST /api/bot100/tokens/count` — 与实际 chat 走同一条路径，参数 `system_replace` / `builder_compact` 与 ChatRequest 同名字段对齐。
- `POST /api/bot100/chat` — 字段 `system` 默认追加在 builder 之上；`system_replace=True` 才完全替代；`builder_compact=True` 用紧凑模式（仅 L0/L1/L2/L4/L7/L8）。

### 紧急回退

- 环境变量 `BOT100_DISABLE_PROMPT_BUILDER=1` → builder 完全跳过，`req.system` 直接当 base_system（旧行为）。
- 单次请求 `system_replace=True` → 仅本次绕过。
- 修改身份文件后需 `bot100 restart`，静态层只在启动时加载。

分层架构的实现见 `src/harness/system_prompt.py`（`SystemPromptBuilder`）。

---

## Context Router (按需加载)

非 ProSpec 任务的领域知识通过 `ContextRouter` 按 action 触发注入，规则定义在 `context_manifest.json`。

| action | 注入的领域上下文 |
|--------|-----------------|
| `scrape_*` | scraping_patterns.md + policy_sources.md |
| `run_its_analysis` | its_methodology.md + its_statsmodels_recipes.md |
| `prospec_*` | PROSPEC.md + 当前 harness 快照 (dynamic_loader) |
| `parse_pdf` / `deep_research` | policy_analysis_framework.md |
| `broadcast_*` | channel_api_services.md |

新增领域知识请注册到 `config/context_manifest.json`（或仓库根 `context_manifest.json` 覆盖），不要追加到本文件。

---

## LLM 配置架构

采用**双文件分离**设计：

| 文件 | 内容 | 安全等级 |
|------|------|----------|
| `.env` | API Keys + `ACTIVE_LLM_PROVIDER` 开关 | 🔴 机密 (.gitignore) |
| `llm_config.json` | 模型名称、Base URL、温度、流式传输、Thinking 等 | 🟢 可提交 |

### 切换模型

```bash
# .env 中修改一行即可切换主模型：
ACTIVE_LLM_PROVIDER=DEEPSEEK
```

### 新增模型

1. 在 `llm_config.json` 的 `providers[]` 中添加 provider 对象
2. 在 `.env` 中添加对应的 `<TAG>_API_KEY=sk-xxx`
3. 无需修改 Python 代码

### Fallback 链

`ACTIVE_LLM_PROVIDER` 指定的模型优先。若失败，自动按 `llm_config.json` 中 `priority[]` 顺序降级到下一个有 API Key 的模型。

---

## 目录结构

```
BOT100/
├── CLAUDE.md                              ← 本文件 (P0 + ProSpec + LLM 配置)
├── bot100                                 # CLI 入口 (start/stop/restart/status/logs/config/doctor)
├── IDENTITY.md, SOUL.md, USER.md, TOOLS.md  # 身份层
├── USAGE.md                               # 使用说明 (11 技能详解)
├── .env                                   # 机密 (API Keys, ACTIVE_LLM_PROVIDER)
├── llm_config.json                        # LLM 多 Provider 静态配置
├── config/context_manifest.json           # ContextRouter 路由规则（根目录同名文件可覆盖）
├── src/services/worker_daemon.py          # Event-Driven Daemon (v4.0, SQLite WAL)
├── run_mcp.py                             # MCP Server 入口 (bot100 mcp)
├── ticket_consumer_base.py                # [Legacy] 跨平台文件任务队列基类
├── run_telegram.py                        # Telegram Bot 入口
├── src/
│   ├── tools_io.py                        # 安全文件 I/O (DataStorage, 支持子目录)
│   ├── connectors.py                      # Telegram / 飞书 / 小红书
│   ├── context_router.py                  # 三层上下文路由 (Core/Domain/Memory) + CJK Token 估算
│   ├── event_queue.py                     # SQLite WAL 事件队列 + FileBridge 兼容层
│   ├── mcp_server.py                      # MCP Server (JSON-RPC stdio, 10 tools)
│   ├── telegram_bot.py                    # Telegram 对话引擎 (流式 + 命令解析)
│   └── harness/                           # 双执行器运行时
│       ├── runtime.py                     # HarnessRuntime 编排器 (execute + execute_stream)
│       ├── executors.py                   # RuleBased + LLMDriven (流式 SSE 支持)
│       ├── llm_provider.py                # 多 Provider 注册表 + Fallback 引擎
│       ├── integration.py                 # 组装工厂 (build_runtime)
│       └── tools/                         # 10 个 BaseTool 实现
│           └── incremental_scraper.py     # 增量抓取工具集 (URL 去重/Checkpoint/三级 Fetcher)
├── .agents/skills/                        # 11 个技能定义
│   └── prospec/                           # 核心研究 Harness
│       ├── protocol/PROSPEC.md
│       ├── protocol/templates/
│       └── experts/                       # 7 个 Expert (IEVBP, COMPARATIVE_POLICY, ...)
├── scripts/                               # Tier 1 脚本 (工具优先调用此处)
├── memory/                                # MECE 5-category 记忆系统
├── data/                                  # 数据存储 (爬取/解析/面板/session traces)
├── logs/                                  # 运行日志
├── tasks/                                 # 任务追踪 (archive/ 存已完成)
├── reference_code/                        # 参考代码 (非运行时)
└── requirements.txt                       # Python 依赖
```

---

## 编码与 Git 规范

- **文件命名**: `camelCase` 或 `snake_case`（与现有文件风格保持一致）
- **Import**: 相对导入 (`from .config import ToolConfig`)
- **Commit**: conventional 格式 — `feat:`, `fix:`, `docs:`, `refactor:`, `test:`
- **Commit 前**: 确认修改文件在写权限边界内（P0 #1）

---

## 跨平台 (Windows 迁移)

| 项目 | macOS / Linux | Windows |
|------|---------------|---------|
| 事件队列 | `data/queue.db` (SQLite WAL) | 同左 |
| Legacy 兼容 | `/tmp/BOT100_Tasks/` (FileBridge 自动桥接) | `%TEMP%\BOT100_Tasks\` |
| venv Python | `venv/bin/python3` | `venv\Scripts\python.exe` |
| 信号处理 | SIGTERM + SIGINT | 仅 SIGINT |

代码已通过 `platform.system()` + `tempfile.gettempdir()` 自动适配，迁移时无需改代码，只需重建 venv + `pip install -r requirements.txt` + `playwright install chromium`。

---

## MCP Server 集成

BOT100 可作为 MCP Server 运行，将 13 个工具（10 研究 + 3 代理级）暴露给任何 MCP 客户端。

```bash
# 启动 MCP Server (stdio transport)
bot100 mcp

# 或直接运行
python run_mcp.py
```

### 接入 MCP 客户端

把 BOT100 作为 MCP Server 注册到任意 MCP 客户端（Claude Desktop、Antigravity、Cursor 等）的
配置文件中。将 `<BOT100_HOME>` 替换为本目录的绝对路径（即包含本 `CLAUDE.md` 的目录），
Windows 下把 `venv/bin/python3` 换成 `venv\Scripts\python.exe`：
```json
{
  "mcpServers": {
    "bot100": {
      "command": "<BOT100_HOME>/venv/bin/python3",
      "args": ["<BOT100_HOME>/run_mcp.py"],
      "env": {
        "PYTHONPATH": "<BOT100_HOME>/src",
        "BOT100_HOME": "<BOT100_HOME>"
      }
    }
  }
}
```

**沙盒变量**: 所有 BOT100 进程必须设置 `BOT100_HOME`（指向当前文件所在目录）。`tools_io.DataStorage` / `runtime_telemetry` / `kairos_daemon` 全部从该变量解析数据根，写操作会被路径前缀检查拦截。`run_mcp.py` 与 `bot100` CLI 启动时会自动 export，外部 launcher 必须显式注入。

### 暴露的能力

| MCP 方法 | 说明 |
|----------|------|
| `tools/list` | 列出全部 13 个工具 + JSON Schema |
| `tools/call` | 执行工具 (approve 级工具需用户确认) |
| `resources/list` | 列出 data/ 目录 + 记忆索引 + .swarm/ 共享状态 |
| `resources/read` | 读取特定资源内容 (bot100:// URI) |

### 代理级工具（MCP 子代理协作）

| 工具 | 说明 |
|------|------|
| `bot100_agent_query` | 委派 LLM (MiniMax M2.7) 多轮 tool_use 推理 |
| `bot100_read_context` | 读取领域记忆 (context_id 或 file_path) |
| `bot100_write_context` | 写入共享上下文 (.swarm/ 或 data/shared_context/) |

### 共享上下文 (.swarm/)

`.swarm/` 目录是 Antigravity 和 BOT100 的双写协作区：
- `context.json` — 机器可读共享状态
- `handshake_log.md` — MCP 连接事件日志
- `task_plan.md` — 当前任务计划 / 委派
- 通过 `bot100_write_context` / `bot100_read_context` 工具安全访问

---

## 自迭代

- 运行时错误 → 追加 `memory/learnings/ERRORS.md`
- 经验积累 → 追加 `memory/learnings/LEARNINGS.md`
- 高频模式提升 → `memory/5_preferences/self_improving.md`
- 每次整理目录/修改架构 → **必须更新本文件的 version + last_updated + 目录结构节**
