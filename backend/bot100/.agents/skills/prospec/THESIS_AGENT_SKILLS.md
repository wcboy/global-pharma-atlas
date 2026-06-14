# 论文 Agent Skill 合同

> Source: the originating research methodology document, Ch4.2--4.4 and Appendix A--D.
> Runtime purpose: give BOT100 Agentic Experts a stable Skill vocabulary for planning, routing, execution and audit.

## Four-role Contract

Planner / Router / Executor / Evaluator are separate responsibilities.

| Role | Responsibility | Must not do |
| --- | --- | --- |
| Planner | Turn a research question into ordered subtasks with dependencies, success criteria and fallback. | Call tools directly or silently replace the target drug, country or policy scene. |
| Router | Select registered Skills, tools and parameters for each subtask. | Route to unregistered abilities without reporting `capability_gap`. |
| Executor | Run the selected Skill/tool and return schema-compliant structured outputs plus logs. | Invent missing fields or drop tool errors. |
| Evaluator | Check schema, evidence traceability, confidence thresholds and cross-Skill consistency. | Upgrade partial engineering evidence into completed research conclusions. |

## Registered Thesis Skills

Each Skill follows the Appendix A contract: `name`, `purpose`, `inputs`, `processing_steps`, `output_schema`, `evidence_requirements`, and `failure_modes`.

| Group | Skill | Purpose | Evidence gate |
| --- | --- | --- | --- |
| D1 | `skill_policy_text_analysis` | Extract content / context / process / actors from policy text. | Every claim has source offset and quote. |
| D1 | `skill_cross_country_comparison` | Build cross-country policy comparison matrices with NULL/N/A reasons. | Each cell has source, timestamp, language and comparability notes. |
| D1 | `skill_stakeholder_analysis` | Structure actor / stance / influence / resources for a policy scene. | Stance and influence scores require text or external evidence. |
| D1 | `skill_policy_instrument_classification` | Classify policy tools as mandatory / authority / treasury / nodality / organization. | Each tool binds to a clause and original quote. |
| D1 | `skill_policy_evaluation` | Evaluate implementation / mechanism / context under Moore 2015 style dimensions. | Every metric has raw data source and calculation basis. |
| D2 | `skill_price_source_discovery` | Discover official or authoritative drug-price sources for `(drug, country)`. | Candidate sources must include domain, maintainer and source type. |
| D2 | `skill_price_field_extraction` | Extract Appendix B price fields from page or file text. | Price, currency, dosage form, strength and pack evidence must co-occur. |
| D2 | `skill_price_anomaly_detection` | Audit price records for price-type, currency and magnitude conflicts. | Anomaly rule, affected fields and review action must be logged. |
| D3 | `skill_policy_entity_extraction` | Extract policy_doc, policy_actor, policy_instrument, medical_entity and geo_temporal entities. | Every entity has occurrences with offsets and quotes. |
| D3 | `skill_policy_relation_extraction` | Extract relation six-tuples using Appendix C relation classes. | Subject, object and relation evidence must all be present. |
| D3 | `skill_issue_resolution_extraction` | Extract issue / cause / measure / expected_outcome chains. | Chains missing any segment are `partial_chain`; implicit outcomes are labeled. |
| D3 | `skill_policy_visualization` | Render graph, timeline or issue-solution path from persisted knowledge objects. | Objects without source anchors are not export-ready. |

## BOT003 Asset Mapping

| Thesis deliverable | BOT003/BOT100/BOT050 runtime mapping |
| --- | --- |
| D1 method Skills | `POLICY_METHODS` plus existing method Experts (`COMPARATIVE_POLICY`, `STAKEHOLDER`, `HE_EVAL`, `IEVBP`). |
| D2 drug-price database Skills | `DRUG_PRICE_DB`, BOT001--BOT003 warehouse, BOT003 read-only price services, `drug_price_*` API/query/export/maintenance tools, `read_file`, `scrape`, `Baidu_Search`. |
| D3 policy knowledge Skills | `POLICY_GRAPH`, BOT050 scene/doc/entity/relation/issue/solution objects, `bot050_*` read-only tools and export/review artifacts. |
| D4 integrated case workflow | `INTEGRATED_POLICY_RESEARCH`, combining D1/D2/D3 outputs under the four-role audit loop. |

## Routing Rules

- Use `POLICY_METHODS` when the user asks for policy text analysis, policy instrument classification, stakeholder analysis, cross-country comparison or policy evaluation as thesis-style Skills.
- Use `DRUG_PRICE_DB` when the user asks for source discovery, price-field extraction, cross-country drug-price matrices, price type alignment or anomaly audit.
- Use `POLICY_GRAPH` when the user asks for policy entity/relation extraction, issue-resolution chains, Policy Graph scene construction, source refs or graph visualization.
- Use `INTEGRATED_POLICY_RESEARCH` when the user asks for an end-to-end medical-policy research report that combines methods, price data, Policy Graph and evidence audit.
- When answering from or maintaining the drug-price database, prefer `drug_price_search_drugs`, `drug_price_get_drug_meta`, `drug_price_get_filters`, `drug_price_get_pricing`, `drug_price_get_chart`, `drug_price_get_country_summary`, `drug_price_get_country_detail`, `drug_price_get_fx_rates`, `drug_price_get_ppp_factors`, `drug_price_get_pivot`, `drug_price_explorer_schema`, `drug_price_explorer_browse`, `drug_price_query_warehouse`, `drug_price_inspect_freshness`, `drug_price_validate_contract`, `drug_price_export_cross_country`, `drug_price_sync_snapshot`, `drug_price_run_resolver`, `drug_price_run_pricing_adapter`, `drug_price_merge_country` and `drug_price_bootstrap_warehouse`; query/audit tools are read-oriented, while merge/bootstrap require approval.
- When answering from an existing BOT050 scene, prefer `bot050_list_scenes`, `bot050_get_scene_graph`, `bot050_find_entities`, `bot050_inspect_entity`, `bot050_list_relations`, `bot050_inspect_relation`, `bot050_list_issues` and `bot050_get_graph_snapshot`; these tools are read-only and must not be treated as mutation authority.

## Audit Rules

- If source evidence is missing, return `NULL + reason`, `partial`, `needs_review` or `human_review_required`; do not smooth it into a completed result.
- Preserve maturity labels: implemented, engineering evidence, partial, needs human review, or capability gap.
- Report unresolved OCR, source_refs, full-material extraction, artificial scoring and expert review gaps as gaps, not as completed findings.
