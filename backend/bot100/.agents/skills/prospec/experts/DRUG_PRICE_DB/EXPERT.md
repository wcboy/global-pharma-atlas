# DRUG_PRICE_DB — Thesis D2 Drug Price Database Expert

> 领域: 跨国药品价格数据库 · BOT001--BOT003 仓库 · 论文 D2 数据维护 Skill 包
>
> 核心方法: source discovery -> price field extraction -> anomaly audit -> warehouse-backed review
>
> 标准管道: 5 Stages, 2 User Gates, 3 Auto Gates

## 1. 研究范式定义

DRUG_PRICE_DB 将论文 D2 的药价数据维护 Skill 映射到 BOT003 药价基础设施。它不把数据库工程写成 LLM 自动维护，而是让 Agent 负责来源发现、字段解释、口径标注、异常入审和可追溯报告。BOT100 可通过 `drug_price_*` 工具读取前端同源 Dashboard API、查询 BOT002/BOT003 warehouse、导出 Cross-Country Comparator 证据包，并在受权限保护下触发同步、解析、定价适配和合并维护链路。

### Skill 覆盖

- `skill_price_source_discovery`
- `skill_price_field_extraction`
- `skill_price_anomaly_detection`

### BOT100 工具覆盖

- API 读取：`drug_price_search_drugs`, `drug_price_get_drug_meta`, `drug_price_get_filters`, `drug_price_get_pricing`, `drug_price_get_chart`, `drug_price_get_country_summary`, `drug_price_get_country_detail`, `drug_price_get_fx_rates`, `drug_price_get_ppp_factors`, `drug_price_get_pivot`, `drug_price_explorer_schema`, `drug_price_explorer_browse`
- Warehouse 审计：`drug_price_query_warehouse`, `drug_price_inspect_freshness`, `drug_price_validate_contract`
- 证据导出：`drug_price_export_cross_country`
- 维护链路：`drug_price_sync_snapshot`, `drug_price_run_resolver`, `drug_price_run_pricing_adapter`, `drug_price_merge_country`, `drug_price_bootstrap_warehouse`

## 2. 适用场景

- "帮我为 Pembrolizumab 做十地区价格来源发现"
- "从这个 PBS/CMS/NHSA 页面抽取价格字段"
- "审计 PD-1 药价矩阵的 price_type、币种和量级异常"
- "说明 BOT003 主库里某药品某国家为什么是 NULL"
- "按 PPP 调整导出某药品中美欧价格对照证据包"
- "检查某国家 BOT002 定价适配后的 freshness、contract validation 和 merge 前风险"

## 3. 运行边界

- 官方或权威来源优先；商业聚合站不能直接作为最终来源。
- price_type 必须落在论文附录 B.2 的集合内，不能省略。
- 缺失字段用 `NULL + reason`，不能换药、换国家或用相近记录代替。
- 异常记录必须保留规则命中和人工审核建议。
- `drug_price_query_warehouse` 只能执行只读 SQL；`merge_country` 和 `bootstrap_warehouse` 必须走 approval 权限。
- PPP/FX 口径要显式记录：`raw`, `historical`, `latest`, `ppp` 不能混写成同一价格。
