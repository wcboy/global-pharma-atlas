# BOT003 重构设计稿 — MCP + Dashboard 双接口、剥离独立 Agent

| 字段 | 值 |
|---|---|
| 文档 ID | `2026-04-18-bot003-mcp-refactor-design` |
| 状态 | Approved（待 writing-plans 转化为执行计划） |
| 范围 | Phase 1 — 重构、加固、归档；Phase 2（前端优化）另立 spec |
| 创建日期 | 2026-04-18 |
| 主要相关文件 | `BOT003/`、`BOT002/data/04_warehouse/master_database_v3.duckdb` |

---

## 1. 背景与动机

BOT003 当前是一个独立 Agent（Telegram bot + ticket consumer + 内部 LLM + 46+ 工具的 MCP server），承担数据可视化职责。问题：

- **架构债**：身份层 / LLM / Telegram / ticket 与可视化逻辑耦合，无法被其他 Agent 干净地复用
- **数据层错位**：Flask backend 硬编码指向 BOT002 旧路径 `db_build/00_data/04_staging/`，BOT002 当前 warehouse 已搬到 `data/04_warehouse/`，dashboard 当前启动即崩
- **安全**：`config.py` 含明文 LLM API keys，CORS wildcard 开放，无 SQL 注入防御
- **混乱目录**：`pharma_workspace/` 包装层 + `skills/` + `harness/` + `.agents/` 多套并存，无标准 Python 项目布局

**重构目标**：BOT003 从"独立 Agent"降级为"BOT002 数据库的只读查询服务 + 政策可视化库"，对外暴露 19 个精选 MCP 工具 + 一套 Web Dashboard，可被 Claude Code 或其他 Agent 直接调用。

---

## 2. 架构总览

```
         ┌──────────────────────────────────────────────────┐
         │                  External Clients                │
         │  Claude Code · 其他 Agent · 浏览器用户             │
         └──────┬──────────────┬───────────────┬────────────┘
                │ stdio        │ HTTP          │ HTTP
                │ JSON-RPC     │ JSON          │ static+JSON
         ┌──────▼──────┐ ┌─────▼─────┐  ┌──────▼──────┐
         │ MCP Server  │ │ Flask API │  │ React SPA   │
         │ 19 tools    │ │ /api/*    │  │ (Vite build)│
         └──────┬──────┘ └─────┬─────┘  └──────┬──────┘
                │              │               │
                └──────┬───────┴───────┬───────┘
                       │               │
              ┌────────▼──────┐ ┌──────▼──────┐
              │ src/bot003/   │ │ src/bot003/ │
              │ analytics/    │ │ viz/        │
              └───────┬───────┘ └──────┬──────┘
                      │                │
                      └────────┬───────┘
                               │
                     ┌─────────▼─────────┐
                     │ src/bot003/db/    │
                     └─────────┬─────────┘
                               │ read-only
                     ┌─────────▼─────────┐
                     │  BOT002 warehouse │
                     │  master_db_v3     │
                     └───────────────────┘
```

**不变量**：
- BOT003 对 BOT002 DB **永远只读**（`duckdb.connect(..., read_only=True)`）
- `analytics/` 与 `viz/` 是**纯库**：无网络、无全局状态、无 env 依赖
- 所有对外接口从 `src/bot003/config.py` 读 env，底层库不读 env
- 前端唯一后端依赖是 Flask `/api/*`，不直连 DuckDB、不调用 MCP
- **完全剥离**：LLM 调用、Telegram、ticket 消费、agent 身份、内部 memory、web_search、ngrok、pdf 工具、通用画图

---

## 3. 目标目录结构

```
BOT003/
├── README.md                          # 使用者入口：跑、接、调
├── BOT_MANIFEST.json                  # 精简清单（无 identity_files / telegram_token_ref / agent_council）
├── pyproject.toml
├── .env.example                       # 提交
├── .env                               # gitignored
├── .gitignore
│
├── src/bot003/
│   ├── __init__.py                    # __version__ = "2.0.0"
│   ├── config.py                      # dotenv + Settings dataclass，仅此处读 env
│   ├── db/
│   │   ├── connection.py              # 路径发现、read-only 连接、缓存
│   │   ├── schema.py                  # COUNTRY_BRAND_COL / COUNTRY_LABELS 常量
│   │   └── queries.py                 # list_drugs / get_pricing_panel 纯函数
│   ├── analytics/
│   │   ├── fx.py                      # 自 backend/modules/fx.py
│   │   ├── ppp.py                     # 自 backend/modules/ppp.py
│   │   ├── its_did.py                 # ITS / DID 统计计算
│   │   └── stats.py                   # t-test / pivot / analyze_csv
│   ├── viz/
│   │   ├── policy_charts.py           # 8 政策图
│   │   ├── geo_map.py                 # china_map / world_map
│   │   ├── animated.py                # animated_chart / bar_race
│   │   ├── dashboard.py               # generate_dashboard
│   │   ├── _theme.py                  # 共享 mpl/plotly 样式
│   │   └── _geodata/                  # 地图 GeoJSON
│   ├── mcp/
│   │   ├── server.py                  # stdio JSON-RPC 主循环
│   │   └── tools.py                   # 19 工具注册 + JSON Schema
│   └── dashboard/
│       ├── app.py                     # Flask app 工厂
│       └── routes/
│           ├── health.py
│           ├── drugs.py
│           ├── pricing.py
│           ├── compare.py
│           └── map.py
│
├── web/                               # 前端（Vite + React + TS）
│   ├── package.json / vite.config.ts / tsconfig*.json
│   ├── components.json / eslint.config.js
│   ├── index.html
│   ├── public/
│   └── src/                           # 自 pharma_workspace/frontend/src 原样迁入
│
├── tests/
│   ├── conftest.py
│   ├── fixtures/
│   │   ├── sample_pricing.csv
│   │   ├── sample_studies.json
│   │   └── tiny_warehouse.duckdb      # 直接进 git（10MB 内）
│   ├── unit/                          # config / db / analytics / viz_smoke
│   ├── integration/                   # mcp_server / security / dashboard_routes
│   └── e2e/                           # full_pipeline
│
├── docs/
│   ├── architecture.md
│   ├── mcp-tools.md                   # 19 工具清单 + 调用示例
│   ├── dashboard-api.md
│   ├── deployment.md
│   ├── claude-code-integration.md
│   └── specs/
│       └── 2026-04-18-bot003-mcp-refactor-design.md   # 本文档
│
├── output/.gitkeep                    # gitignored 内容
├── logs/.gitkeep                      # gitignored 内容
└── .github/workflows/ci.yml
```

**归档目标**：`_DEPRECATED_ARCHIVE/BOT003_refactor_2026-04-18/`（父目录级，已存在 `_DEPRECATED_ARCHIVE/`）。归档保留原 BOT003 目录结构，子目录按语义重组：`agent_layer/`、`skills_original/`、`pharma_workspace_backend/`、`mcp_server_v1.py`、`output_legacy/`、`memory/`、`tasks/`、`logs/`、`__pycache__/`、`requirements*.txt`。

---

## 4. 文件迁移清单

### 4.1 搬进 `src/bot003/` 并重构

| 来源 | 目标 | 备注 |
|---|---|---|
| `pharma_workspace/backend/modules/fx.py` | `src/bot003/analytics/fx.py` | 去 I/O 默认值，改用 Settings |
| `pharma_workspace/backend/modules/ppp.py` | `src/bot003/analytics/ppp.py` | 同上 |
| `pharma_workspace/backend/app.py` (2468 行) | `src/bot003/dashboard/app.py` + `routes/*.py` | 按域拆分 |
| `skills/policy_chart_skill.py` | `src/bot003/viz/policy_charts.py` | 剥离 TOOLS schema，移交 mcp/tools.py |
| `skills/geo_map_skill.py` | `src/bot003/viz/geo_map.py` | 同上 |
| `skills/animated_chart_skill.py` | `src/bot003/viz/animated.py` | 同上 |
| `skills/data_processing_skill.py`（部分） | `src/bot003/analytics/stats.py` | 仅留 analyze_csv / pivot_table / statistical_test |
| `skills/web_drawing_skill.py`（仅 generate_dashboard） | `src/bot003/viz/dashboard.py` | 单函数迁入 |
| `skills/geodata/` | `src/bot003/viz/_geodata/` | 原样 |
| `mcp_server.py` | `src/bot003/mcp/server.py` + `tools.py` | 拆为两文件 |

### 4.2 搬进 `web/`

| 来源 | 目标 | 备注 |
|---|---|---|
| `pharma_workspace/frontend/{package.json,vite.config.ts,tsconfig*.json,index.html,components.json,eslint.config.js}` | `web/` 同名 | 迁入 |
| `pharma_workspace/frontend/{src,public}/` | `web/{src,public}/` | 原样 |
| `pharma_workspace/frontend/{node_modules,dist}/` | — | **不迁**，重新 install/build |
| `pharma_workspace/frontend/{consolidate.py,package-lock.json}` | 归档 | |
| `pharma_workspace/frontend/README.md` | 归档 | 内容并入根 README |

### 4.3 归档（移到 `_DEPRECATED_ARCHIVE/BOT003_refactor_2026-04-18/`）

```
agent_layer/
  ├── .agents/, SOUL.md, HEARTBEAT.md, AGENTIC_UPGRADE_PLAN.md
  ├── llm_client.py, telegram_service.py
  ├── ticket_consumer.py, ticket_consumer_base.py
  ├── harness/                         # BaseTool + ToolRegistry
  └── config.py                        # 含 LLM API keys 的原版（不再被 import）
skills_original/
  ├── data_viz_skill.py, web_drawing_skill.py（剩余部分）
  ├── web_search_skill.py, pdf_ops_skill.py, ngrok_skill.py
  ├── nano_spec_skill.py, memory_skill.py, file_ops.py
  ├── memory/, SKILLS_INDEX.md
mcp_server_v1.py                       # 含 bot003_agent_query 的原版
memory/, tasks/, logs/, output_legacy/
data_workspace/, frozen-requirements.txt, requirements.txt
pharma_workspace/{backend/modules/,frontend/{consolidate.py,README.md}}
__pycache__/
README.md                              # 新建：归档说明 + 反向映射 + 安全提醒
```

### 4.4 新建（从零）

`src/bot003/__init__.py`、`config.py`、`db/{__init__,connection,schema,queries}.py`、`analytics/{__init__,its_did}.py`、`viz/{__init__,_theme}.py`、`mcp/{__init__,tools}.py`、`dashboard/{__init__}.py` + `routes/{__init__,health,drugs,pricing,compare,map}.py`、`tests/conftest.py` + 15 个测试文件、5 份 docs、`pyproject.toml`、`.env.example`、`.gitignore`、`output/.gitkeep`、`logs/.gitkeep`、`BOT_MANIFEST.json`（精简）、`README.md`、`.github/workflows/ci.yml`、`.pre-commit-config.yaml`。

---

## 5. MCP 层契约

**Server 元信息**
- 名称：`bot003-pharma-viz`
- 版本：`2.0.0`
- 协议：MCP `2024-11-05`，stdio JSON-RPC
- 启动方式：`python -m bot003.mcp.server`
- 启动横幅完整输出 BOT002 DB 路径、版本号、19 个工具名

**客户端配置**
```jsonc
{
  "mcpServers": {
    "bot003-pharma-viz": {
      "command": "<repo-root>/.venv/bin/python",
      "args": ["-m", "bot003.mcp.server"],
      "cwd": "<repo-root>",
      "env": {
        "BOT002_DB_PATH": "data/04_warehouse/master_database_v3.duckdb"
      }
    }
  }
}
```

### 5.1 19 个工具

| # | 工具名 | 入参（关键） | 输出 | 实现 |
|---|---|---|---|---|
| 1 | `query_bot002_db` | `sql`, `limit=1000` | `{rows, row_count, truncated}` | `db/queries.py::run_safe_query` |
| 2 | `list_drugs` | `keyword?, atc_code?, country?, limit=100` | `{drugs:[...]}` | `db/queries.py::list_drugs` |
| 3 | `get_pricing_panel` | `drug_id, countries, currency="USD", apply_ppp=false` | `{panel:[...]}` | `db/queries.py::get_pricing_panel` |
| 4 | `generate_its_chart` | `data_path｜inline, intervention_date, outcome_col, time_col, output_path?` | `{path}` | `viz/policy_charts.py` |
| 5 | `generate_did_chart` | `data, treatment_col, time_col, outcome_col` | `{path}` | 同上 |
| 6 | `generate_forest_plot` | `studies:[{name,effect,ci_low,ci_high}]` | `{path}` | 同上 |
| 7 | `generate_sankey` | `nodes, links, format="html"｜"png"` | `{path}` | 同上（PNG 走 kaleido） |
| 8 | `generate_radar_chart` | `categories, series` | `{path}` | 同上 |
| 9 | `generate_funnel_chart` | `stages` | `{path}` | 同上 |
| 10 | `generate_waterfall` | `categories, values` | `{path}` | 同上 |
| 11 | `generate_lorenz_curve` | `values, label?` | `{path, gini}` | 同上 |
| 12 | `generate_china_map` | `province_data, metric_label?` | `{path}` | `viz/geo_map.py` |
| 13 | `generate_world_map` | `country_data, metric_label?` | `{path}` | 同上 |
| 14 | `generate_animated_chart` | `data_path, time_col, value_col, series_col?` | `{path}` (gif/mp4) | `viz/animated.py` |
| 15 | `generate_bar_race` | `data_path, time_col, entity_col, value_col, top_n=10` | `{path}` | 同上 |
| 16 | `analyze_csv` | `path, head_rows=5` | `{shape, dtypes, missing, sample}` | `analytics/stats.py` |
| 17 | `pivot_table` | `path, index, columns?, values, aggfunc="mean"` | `{path, preview}` | 同上 |
| 18 | `statistical_test` | `path, test_type, cols` | `{statistic, pvalue, interpretation}` | 同上 |
| 19 | `generate_dashboard` | `data_path, layout, title?` | `{path}` (HTML) | `viz/dashboard.py` |

### 5.2 `query_bot002_db` 安全契约

- SQL AST 解析（`sqlglot.parse_one`），根节点必须是 `Select / Subquery / With`，否则拒绝
- 任何 `INSERT / UPDATE / DELETE / DROP / ATTACH / CREATE / PRAGMA / COPY` 一律拒绝
- 未带 `LIMIT` 的 query 自动追加 `LIMIT 1000`
- 即使带 `LIMIT 100000`，硬上限 **`MAX_ROWS = 50000`** —— 超过截断 + `truncated: true`
- 单查询超时 10s（DuckDB `statement_timeout`）
- 结果集 5MB 上限

---

## 6. 安全加固

### 6.1 凭据与环境
- `.env` gitignored；`.env.example` 提交模板，无真实 key
- LLM API keys 随 `llm_client.py` 一起归档；归档目录配 README 提醒"含历史凭据，勿公开分享"
- `Settings` 缺失必填项 fail-fast
- 日志写入前过滤：`re.sub(r'sk-[A-Za-z0-9]{20,}', '***REDACTED***', msg)`

### 6.2 BOT002 数据库
- 物理只读：`duckdb.connect(..., read_only=True)`
- MCP 入口：SQL AST 白名单（仅 SELECT/CTE）
- Flask 入口：所有 SQL 走参数化绑定，杜绝拼接
- DB 路径不暴露到 HTTP/MCP 错误响应

### 6.3 Flask Dashboard
- CORS 白名单（`Settings.cors_origins`），禁止 wildcard
- 关闭 `debug` + reloader
- 静态资源限定在 `web/dist/`，禁止 `send_from_directory` 接收用户路径
- 所有 `/api/*` 入参用 `pydantic` 模型校验
- 三个最小安全 header：`Content-Security-Policy: default-src 'self'`、`X-Frame-Options: DENY`、`X-Content-Type-Options: nosniff`
- `Settings.expose_db_metrics=False` 时 `/api/health` 不返回详细 metrics
- **不加** rate limiting（毕业演示场景）

### 6.4 MCP 服务
- stdout 严格只输出 JSON-RPC
- 所有工具入参经 JSON Schema 校验
- 输出路径白名单：`Path.resolve()` 后必须 `is_relative_to(Settings.output_dir)`
- `data_path` 入参白名单：必须在 `Settings.data_search_dirs` 之一
- 单工具超时：图表 60s / DB 查询 10s
- Process-level 资源上限：`RLIMIT_AS = 1GB`，动画类放宽到 2GB

### 6.5 文件系统
- `output/` 写入文件名 sanitize：`^[a-zA-Z0-9_\-./]+$`
- 拒绝绝对路径作为输出
- 文件名长度 ≤ 255，扩展名白名单 `{.png,.jpg,.html,.csv,.gif,.mp4,.pdf}`

### 6.6 依赖与构建
- `pyproject.toml` 锁定主要依赖最小版本（`duckdb>=1.0`、`flask>=3.0`、`sqlglot>=23`、`pydantic>=2.0`、`kaleido`）
- `pip-compile` 生成 `requirements.lock`（可选）
- 移除并重建 `web/node_modules` 与 `dist/`，跑一次 `npm audit`

---

## 7. 测试策略

### 7.1 测试树

```
tests/
├── conftest.py                       # tmp_output_dir, tiny_db, mcp_client, flask_client
├── fixtures/
│   ├── sample_pricing.csv
│   ├── sample_studies.json
│   ├── tiny_warehouse.duckdb         # 由 _build_tiny_db.py 生成，进 git
│   └── _build_tiny_db.py
├── unit/
│   ├── test_config.py                # .env 加载、fallback、缺项 fail-fast
│   ├── test_db_connection.py         # 路径发现、只读、缓存
│   ├── test_db_queries.py            # list_drugs / get_pricing_panel 结构
│   ├── test_analytics_fx.py
│   ├── test_analytics_ppp.py
│   ├── test_analytics_stats.py       # vs scipy/pandas 真值
│   └── test_viz_smoke.py             # 12 个图表函数 smoke：文件存在 + size > 1KB
├── integration/
│   ├── test_mcp_server.py            # initialize / tools/list / 3 个 tools/call
│   ├── test_mcp_security_sql.py      # INSERT/DROP/PRAGMA 被拒；SELECT 通过
│   ├── test_mcp_security_path.py     # 路径遍历被拒
│   ├── test_mcp_row_cap.py           # 50001 行 query 截断
│   ├── test_dashboard_routes.py
│   ├── test_dashboard_cors.py
│   └── test_dashboard_pydantic.py
└── e2e/
    └── test_full_pipeline.py
```

### 7.2 验收门槛

- 全套 `pytest tests/` **0 failure**
- 至少 4 个 `test_security_*` 全过
- 12 个 `test_viz_smoke` 全过
- MCP `tools/list` 精确返回 19

### 7.3 不测

- React 前端组件（Phase 2 处理）
- 真实 BOT002 数据库的完整数据正确性
- 视觉回归

---

## 8. 交付物 + 退出标准

### 8.1 物理交付物

```
✅ src/bot003/                      约 25 个 .py
✅ web/                             Vite + React 工程
✅ tests/                           约 15 个测试文件 + tiny_warehouse.duckdb
✅ docs/                            5 份 + specs/
✅ pyproject.toml + .env.example + .gitignore + README.md
✅ BOT_MANIFEST.json                精简版
✅ .github/workflows/ci.yml         pytest + ruff/black + npm build
✅ .pre-commit-config.yaml          ruff + black + 检查 .env 不入库
✅ _DEPRECATED_ARCHIVE/BOT003_refactor_2026-04-18/    完整归档 + README
```

### 8.2 退出标准（每条可验证）

| # | 验收项 | 验证命令 |
|---|---|---|
| 1 | BOT003/ 顶层只剩新结构 | `ls BOT003/` 与 §3 一致 |
| 2 | `pip install -e BOT003/` 成功 | `python -c "import bot003; print(bot003.__version__)"` → `2.0.0` |
| 3 | `pytest tests/` 0 failure | exit 0 |
| 4 | MCP `tools/list` 返回精确 19 个 | `echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' \| python -m bot003.mcp.server \| jq '.result.tools \| length'` → `19` |
| 5 | Flask `/api/health` 返回 200 + `fact_records` 字段 | `curl http://127.0.0.1:5001/api/health` |
| 6 | `web/` `npm install && npm run build` 成功 | `web/dist/` 生成 `index.html` 与 `assets/` |
| 7 | 浏览器手测能看到至少一国 widget 取数成功 | 截图存档 |
| 8 | `query_bot002_db` 用 `INSERT INTO ...` 试探被拒 | 集成测试 + 手工 echo |
| 9 | 归档目录存在 + 含 `agent_layer/`、`skills_original/`、`mcp_server_v1.py` | `ls _DEPRECATED_ARCHIVE/BOT003_refactor_2026-04-18/` |
| 10 | 仓库无任何 `sk-` API key | `git ls-files \| xargs grep -l 'sk-[A-Za-z0-9]\{30,\}'` 返空 |
| 11 | `BOT_MANIFEST.json` 不含 `identity_files / telegram_token_ref / agent_council` | `jq` 检查 |
| 12 | `pre-commit run --all-files` 全过 | exit 0 |
| 13 | `.github/workflows/ci.yml` 跑通（若启用 git remote） | GitHub Actions 绿勾 |

### 8.3 执行节奏（约 10 个原子提交）

1. **C1** 建归档目录 + 移走 agent_layer
2. **C2** 移走 skills_original + mcp_server_v1 + tasks/memory/output 旧物
3. **C3** 建 `src/bot003/` 骨架 + `pyproject.toml` + `.env.example` + `config.py` + `db/`
4. **C4** 迁 `analytics/` + 单元测试
5. **C5** 迁 `viz/` + smoke tests
6. **C6** 建 `mcp/server.py` + `tools.py` + 19 工具 + 安全测试
7. **C7** 迁 `dashboard/` Flask + 拆 routes + pydantic + CORS 加固
8. **C8** 搬 `web/` 前端 + 跑通 build + 端到端手测
9. **C9** 写 `docs/` 5 份 + 更新 README + BOT_MANIFEST 精简
10. **C10**（subagent: haiku）CI workflow + pre-commit + .gitignore 完整化
    - 若 CI 首跑失败需排查，subagent 升回 sonnet

每个 commit 跑相关测试，message 用 conventional commits 前缀（`refactor:` / `feat:` / `test:` / `docs:` / `ci:`）。

### 8.4 不做（明确划出 Phase 1 范围）

- ❌ React 组件改动（保留 Phase 2）
- ❌ Dashboard UI 视觉改动
- ❌ 数据库 schema 改动
- ❌ 性能优化
- ❌ 国际化补完
- ❌ 任何新功能

### 8.5 Phase 2 预告（仅记录）

- `ui-ux-pro-max` skill 跑设计审计
- 抽 CountryWidget 系列重复代码
- React Query 接管 API 状态
- ECharts 主题统一 + 响应式断点

---

## 9. 关键决策记录（Decisions）

| # | 决策 | 备选 | 选定理由 |
|---|---|---|---|
| D1 | 保留 dashboard = `pharma_workspace/frontend` | output/ 下任一 HTML dashboard | 唯一完整 React 工程，最"正规" |
| D2 | MCP 暴露：BOT002 查询 + 政策图表 + 地理图 | 全留 / 全删通用画图 | 留独有价值（跨国数据 + 政策分析），通用画图调用方自己做 |
| D3 | `src/bot003/` 包布局 | 平铺 | 支持 `pip install -e .`，便于其他 Agent 作为库 import |
| D4 | `web/` 顶层独立 | `frontend/` / `dashboard/` / 保留 `pharma_workspace` | 短、不混进 Python 包、表义清楚 |
| D5 | DB 默认相对路径 + env 覆盖 | 必填 env / 仅硬编码 | 克隆即可跑，部署时 env 覆盖 |
| D6 | `output/` 全清空 + `.gitkeep` 占位 | 留样例 | 用户明示无需保留 |
| D7 | LLM API keys 直删随归档消失，不迁 .env | 迁 .env 并保留 | 整个 LLM 调用链归档，无运行时需求 |
| D8 | `dashboard/routes/` 按域拆分 2468 行 app.py | 单文件 | 可维护性 + 测试隔离 |
| D9 | MCP 仅 SELECT/CTE 白名单（AST 解析） | 关键字黑名单 | 解析比黑名单稳；AST 解析杜绝绕过 |
| D10 | `query_bot002_db` 硬上限 50000 行 | 仅依赖 LIMIT | 防内存炸 |
| D11 | 不加 rate limiting | 加 flask-limiter | 毕业演示场景，加了无收益 |
| D12 | MCP 启动横幅暴露 DB 路径 | 仅哈希 | 调试便利，本地场景可接受 |
| D13 | `tiny_warehouse.duckdb` 直接进 git | git-lfs | 10MB 内可接受 |
| D14 | CI/pre-commit 用 haiku subagent | opus / sonnet | 模板化任务，命中"机械任务降级"惯例 |
| D15 | 归档区在父目录 `_DEPRECATED_ARCHIVE/`，不在 BOT003 内 | 内部归档 | 与项目级既有归档目录统一 |
| D16 | Sankey 同时支持 HTML + PNG（kaleido） | 仅 HTML | 静态报告需要 |

---

## 10. 后续步骤

1. **本文档由用户 review** —— 等待批准
2. 调用 `writing-plans` skill 将本设计转化为可执行的 PLAN（拆 10 个 commit 的具体任务）
3. 进入实施阶段
