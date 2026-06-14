# TOOLS (BOT100 Capabilities)

BOT100 拥有以下专属组件，并且可以在跨进程任务 ( worker_daemon ) 中通过行动名字调用它们：

## 1. URL Scraping (`scrape`)
- **Canonical tool**: `scrape`
- **Profiles**: `auto` (default), `policy`, `web`
- **Engine**: `curl_cffi` → `requests` → `Playwright`, with HTML → Markdown extraction and raw artifact fallback.
- **Input schema**:
  - `url` (required): single HTTP/HTTPS URL.
  - `profile` (optional, default `auto`): `web`, `policy`, or `auto`.
  - `country` (optional, default `cn`): policy keyword/blacklist profile; `tw`/`au` currently fall back to CN with metadata.
  - `output_dir` (optional): override artifact directory.
  - `force` (optional, default `false`): bypass URL-hash cache.
  - `keywords` (optional): one-call policy keyword override.
  - `min_content_chars` (optional): one-call validation length override.
  - `required_keyword_count` (optional, default policy `2`): one-call policy keyword threshold override.
- **Output**: returns `profile_requested`, `profile_resolved`, `profile_resolution_reason`, `decision_trace`, fetch diagnostics, relevance metadata, validation action, checkpoint stats, and saved artifact metadata.
- **Compatibility aliases**:
  - `scrape_policy`: alias for `scrape` with `profile=policy`; keeps old input schema.
  - `scrape_web`: alias for `scrape` with `profile=web`; keeps old input schema.

## 2. Document Parsing (`parse_pdf_mineru`)
- **Engine**: MinerU/OpenDataLoader-PDF
- **Usage**: 支持公式、结构化政策细目，解析多页文件并提取资助金额等属性对。

## 3. ITS Analytics (`run_its_analysis`)
- **Engine**: statsmodels/pandas, matplotlib
- **Usage**: 在给定输入的时间序列 CSV 数据和具体的干预切点后，运行回归检验输出 P-Value 及差异表，绘图生成。

## 4. Omni-Channel Broadcasting (`broadcast_findings`)
- **Endpoints**:
  - `telegram`: 发送给绑定的 Bot（用户名见 `.env` 的 `TG_BOT100_TOKEN` 配置）
  - `feishu`: Lark Open API 的即时审批/通告流
  - `xiaohongshu`: Little Red Book 自媒体自动化文案和图谱发表
- **Usage**: 对产出的政策洞察提供直接的分发渠道。

## 5. Local File I/O (`src/tools_io.py`)
由于挂靠宿主环境，BOT100 能对 `${BOT100_HOME}/data/` 进行安全的、被审查的 JSON/CSV 文件存储与读写（沙盒边界由 `_secure_path` 强制 + `utils.env_config.assert_inside_sandbox()` 二级保护）。

## 6. BOT050 Policy Graph Read Bridge (`bot050_*`)
- **Boundary**: read-only HTTP bridge from BOT100 to BOT050. Only GET requests are implemented.
- **Base URL**: `BOT050_BASE_URL`, default `http://127.0.0.1:8050`.
- **MCP exposure**: these are normal BOT100 `BaseTool` instances, so BOT100's MCP server exposes them through `tools/list`.
- **Tools**:
  - `bot050_list_scenes`: list BOT050 scenes and graph counts.
  - `bot050_get_scene_graph`: read `/api/scenes/{scene_id}/export?format=json`.
  - `bot050_find_entities`: search labels, aliases, descriptions, actor types and tags.
  - `bot050_inspect_entity`: read one entity and its incident scene relations.
  - `bot050_list_relations`: list relations with resolved endpoint labels.
  - `bot050_inspect_relation`: read one relation with source/target details.
  - `bot050_list_issues`: list policy-implementation issues with solutions and resolved anchors.
  - `bot050_get_graph_snapshot`: compact scene inventory across entities, relations, groups, issues and solutions.
- **Not exposed**: create, patch, delete, agent draft, ingestion, upload, attachment download or any mutation-style BOT050 capability.

## 7. Cross-Country Drug Price Database Bridge (`drug_price_*`)
- **Dashboard API base URL**: `BOT003_DASHBOARD_BASE_URL`, default `http://127.0.0.1:5001`.
- **API-backed tools**: `drug_price_search_drugs`, `drug_price_get_drug_meta`, `drug_price_get_filters`, `drug_price_get_pricing`, `drug_price_get_chart`, `drug_price_get_country_summary`, `drug_price_get_country_detail`, `drug_price_get_fx_rates`, `drug_price_get_ppp_factors`, `drug_price_get_pivot`, `drug_price_explorer_schema`, `drug_price_explorer_browse`.
- **Evidence export**: `drug_price_export_cross_country` posts the same payload shape as the frontend Cross-Country Comparator, including FX modes (`raw`, `historical`, `latest`, `ppp`) and PPP normalization (`fxMode=ppp` -> `targetCurrency=INTL`). Permission: `notify`.
- **Warehouse read/audit**: `drug_price_query_warehouse` is read-only SQL guarded to `SELECT / WITH / SHOW / DESCRIBE / PRAGMA`; `drug_price_inspect_freshness` and `drug_price_validate_contract` call BOT002 freshness and validation routines. Permission: `auto`.
- **Maintenance pipeline**: `drug_price_sync_snapshot`, `drug_price_run_resolver`, and `drug_price_run_pricing_adapter` call BOT002 update stages with `notify`; `drug_price_merge_country` and `drug_price_bootstrap_warehouse` are `approve` because they replace/rebuild warehouse state.
- **MCP exposure**: all `drug_price_*` capabilities are normal BOT100 `BaseTool` instances and appear through BOT100 MCP `tools/list` with the same permissions.

## 8. Agent Workspace Governance
- **Machine-readable catalog**: `config/tool_catalog.json` is the source of truth for tool layer, domain, permission, side effect, owner, read/write boundary, memory context, and use case.
- **Runtime injection**: `ToolRegistry.get_all_schemas()` appends compact catalog metadata to tool descriptions and returns a `catalog` object, so chat tool-use and `/api/bot100/tools` see the same governance data.
- **Memory routing**: `config/context_manifest.json` routes `bot050_*`, `drug_price_*`, scraping, ITS, ProSpec, broadcast, and memory-maintenance actions to their specific memory files.
- **Human-readable memory**: `memory/3_methods_tools/tool_hierarchy.md` explains the layer model; `memory/5_preferences/memory_governance.md` defines when BOT100 should read, write, and avoid writing memory.
- **Audit**: run `python scripts/audit_agent_workspace.py --json` to verify catalog coverage, permission consistency, high-risk tool gates, and context/memory path validity.
