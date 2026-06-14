# Changelog

All notable changes to this project will be documented in this file.

## [2.0.0] - 2026-04-18

### Changed — MCP-only refactor (BOT002 重构)

按 `docs/superpowers/specs/2026-04-17-bot002-refactor-design.md` 完成 34 task 的一次性重构：BOT002 收敛为 Claude Code 后端 MCP server，共 9 个工具。

- **安全加固**：API key 从代码迁至 `.env`（dotenv 载入，log 脱敏）；`BOT002_DATA_ROOT` 作为可覆盖数据根；移除全部 Telegram / Ticket consumer 入口。
- **数据区重组**：`data/01_raw/bot001_snapshots/<ts>/` 归档 BOT001 washed CSV + `_MANIFEST.json`；`data/02_dictionaries/{resolver,contracts}/` 汇入字典/契约基线；`data/03_staging/{resolved,priced,parity}/` 放中间产物；`data/04_warehouse/` 存 `master_database_v3.duckdb`（14 表 DuckDB v3 架构）+ 基线快照。
- **代码包**：新 `src/bot002/` 以 `etl/ llm/ pricing/ resolvers/ mcp/tools/` 五段式组织；每国 resolver / pricing adapter 按共享契约（BaseResolver、BasePricingAdapter + heuristic / synonym / pricing common / parser / normalizer / classifiers）逐字移植，保留清洗/翻译逻辑。
- **9 个 MCP 工具**：`sync_bot001_snapshot`、`run_resolver`、`run_pricing_adapter`、`validate_contract`、`bootstrap_warehouse`、`merge_country`、`query_warehouse`、`inspect_freshness`、`parity_check`，经 FastMCP 注册。
- **测试**：124 pytest 用例全 PASS（mcp / etl / resolver / pricing / fixtures）。
- **奇偶校验**：`parity_check` 对照 `baseline_20260417.json` → `passed=True, diffs=[]`。
- **归档**：旧入口 / 旧代码树 / 过期文档整体外迁至项目外的 `_DEPRECATED_ARCHIVE/BOT002_pre-refactor_20260417/` 目录。

### DoD — 重构完工验收

- [x] BOT002 可作为 MCP server 被 Claude Code 调用（`.mcp.json` 已配置）
- [x] 9 个工具齐全（`BOT_MANIFEST.json` v2.0.0）
- [x] 全量 pytest PASS（124 用例，2026-04-18 验证）
- [x] 奇偶校验 PASS（对照 `data/03_staging/parity/baseline_20260417.json`）
- [x] 敏感信息 100% 迁至 `.env`
- [x] 新目录结构（01_raw / 02_dictionaries / 03_staging / 04_warehouse）干净
- [x] 旧代码 / 旧入口归档完毕
- [x] README.md + `docs/新数据库结构.md` 与新布局一致
- [x] 每国 resolver / pricing adapter 清洗/翻译逻辑未丢失（fixture parity 测试逐国验证）
- [ ] Scenario B 端到端烟测（sync→resolver→pricing→merge→query）：BOT002 代码路径已通过 124 测试覆盖；**待 BOT001 产出最新 Washed CSV 后由用户手动触发** `sync_bot001_snapshot(["CN"])` 串连验证。

## [1.1.0] - 2026-03-12

### Fixed
- `country_adapters.py` — `adapter_CN` 适配 BOT001 最新数据结构：`CN_listing_price` 替代旧的 `CN_price` 关键字搜索 + column index 12 兜底逻辑，消除 3,771 条脏价格数据

### Changed
- 全量重跑 Pipeline（Phase 1-5），重建 `master_database.db`
- Fact_Pricing: 5,358,720 条记录，覆盖 AU/CN/DE/FR/IT/JP/KR/TW/UK/US 10 国
- Dim_Drug: 5,693 条（68 手工 + 5,624 ATC 扩展）
- CN spec parse rate 94.0%，价格提取精度提升

## [1.0.0] - 2026-03-04

### Added
- Telegram Bot 核心框架 (`telegram_service.py`)
- SiliconFlow LLM Client，支持 Model Fallback Chain (`llm_client.py`)
- Skills 自动发现与注册系统 (`skills/__init__.py`)
- 文件操作技能：读/写/列目录 (`skills/file_ops.py`)
- 医药数据处理技能：CSV清洗、药物标准化、实体提取 (`skills/data_agent.py`)
- 用户记忆系统：保存/加载/遗忘 (`skills/memory_skill.py`, `memory/memory_manager.py`)
- 核心处理引擎：RxNorm API、BioBERT NER、公司名语义匹配 (`medical_data_agent.py`)
- Neo4j 知识图谱集成能力
- Agent 身份定义 (IDENTITY / SOUL / USER / AGENTS)
- 工作区标准化为 OpenClaw 格式 (`.agents/` 目录结构)
