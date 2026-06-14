# BOT002 — Medical Data Architect (MCP-only)

毕业设计药品数据工程 Agent 的后端工具集。BOT002 以 MCP server 形式被 Claude Code 调用，负责从 BOT001 同步清洗后的原始数据、执行实体解析、价格标准化、DuckDB 仓库构建和只读查询。

## 快速开始

```bash
# 1. 创建并激活虚拟环境
python -m venv .venv && source .venv/bin/activate

# 2. 安装（含 dev 依赖）
pip install -e ".[dev]"

# 3. 拷贝环境变量
cp .env.example .env
# 编辑 .env，填入 MiniMax / ModelArts 的 key

# 4. 冒烟
python -c "from bot002 import config; print(config.log_safe_config())"

# 5. 启动 MCP server（Claude Code 会自动起，手动调试用）
python -m bot002.mcp
```

## 在 Claude Code 中使用

`BOT002/.mcp.json` 已配置。在本目录启动 Claude Code 后 `/mcp` 应可见 9 个工具：

| 工具 | 用途 |
|---|---|
| `sync_bot001_snapshot(countries?)` | 从 BOT001 拉清洗数据到 `data/01_raw/bot001_snapshots/<ts>/` |
| `run_resolver(country, snapshot_id?)` | 对单国 raw 数据跑 resolver，产出 `data/03_staging/resolved/<C>/*.parquet` |
| `run_pricing_adapter(country, resolved_path?)` | 对单国 resolved 数据跑 pricing，产出 `data/03_staging/priced/<C>/*.parquet` |
| `validate_contract(db_path?, baselines_path?)` | 五项契约校验（schema、row counts、constraints、baselines、cross-country） |
| `bootstrap_warehouse(confirm="REBUILD_ALL")` | 克隆基线 DuckDB → PRIMARY_DB，整库首次安装 |
| `merge_country(country, priced_path?)` | 单国事务性增量替换 Fact_Pricing + Detail_<C> + Audit_Log |
| `query_warehouse(sql, limit=1000)` | 只读 SQL 查询（SELECT / WITH / SHOW / DESCRIBE / PRAGMA 开头；禁止 mutation） |
| `inspect_freshness()` | 各国最近同步 / resolved / priced / merged 时间 + 仓库行数统计 |
| `parity_check(baseline_path?)` | 对照 JSON 基线做奇偶校验 |

## 典型流程

```
# 首次全量
sync_bot001_snapshot()
→ (for c in 10 国) { run_resolver(c) → run_pricing_adapter(c) → validate_contract() }
→ bootstrap_warehouse(confirm="REBUILD_ALL")
→ (for c in 10 国) merge_country(c)
→ parity_check()

# 单国增量
sync_bot001_snapshot(["CN"])
→ run_resolver("CN") → run_pricing_adapter("CN")
→ validate_contract() → merge_country("CN")
→ inspect_freshness()
```

## 目录

```
BOT002/
├── src/bot002/       # 代码包（config, etl, llm, pricing, resolvers, mcp/tools/）
├── data/             # 四区数据湖
│   ├── 01_raw/       #   BOT001 snapshot 归档（按 ts）
│   ├── 02_dictionaries/  # resolver 字典、contracts 基线
│   ├── 03_staging/   #   resolved / priced / parity 中间产物
│   └── 04_warehouse/ #   master_database_v3.duckdb + 基线 + archive
├── tests/            # pytest 套件（mcp/, etl/, resolver/, pricing/, fixtures/）
├── docs/             # CHANGELOG + 新数据库结构（14 表 DuckDB v3）
├── .mcp.json         # Claude Code MCP server 配置
├── BOT_MANIFEST.json # BOT 元数据（v2.0.0）
└── pyproject.toml
```

详见 `docs/新数据库结构.md`（14 表 DuckDB v3 架构）和 `docs/CHANGELOG.md`。

## 历史

重构前的 Telegram bot + Ticket consumer + 旧 ETL 脚本树（`db_build/`, `scripts/`, `output/`, `tasks/`, `telegram_service.py` 等）归档至项目外的 `_DEPRECATED_ARCHIVE/BOT002_pre-refactor_20260417/` 目录。
