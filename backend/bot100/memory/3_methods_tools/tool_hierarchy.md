# Tool Hierarchy Governance

BOT100 tools are managed through `config/tool_catalog.json`. The catalog is the
machine-readable source of truth for tool layer, domain, permission, side
effect, owner, read/write boundary, and memory context.

## Layers

| Layer | Purpose | Examples |
| --- | --- | --- |
| `core.runtime` | Runtime health, memory compaction, local maintenance | `self_check`, `compact_conversation`, `trigger_kairos_dream` |
| `io.document` | Local file/document reading and parsing | `read_file`, `parse_pdf` |
| `domain.web_retrieval` | Web/search/scrape intake | `scrape`, `web_search`, `Baidu_Search` |
| `domain.analytics` | Statistical computation | `run_its_analysis` |
| `domain.prospec` | ProSpec project lifecycle | `prospec_create`, `prospec_resume`, `prospec_status` |
| `domain.policy_graph` | BOT050 read bridge | `bot050_get_scene_graph`, `bot050_list_issues` |
| `domain.drug_price` | BOT003/BOT002 drug-price bridge | `drug_price_get_pricing`, `drug_price_merge_country` |
| `external.channels` | External notifications | `broadcast_findings`, `circuit_breaker_escalate` |

## Permission Rules

- `auto`: read-only or low-risk local runtime actions.
- `notify`: local artifact writes, external reads with material cost, or staged maintenance that does not mutate primary warehouse state.
- `approve`: external writes, warehouse writes, destructive rebuilds, or user-visible distribution.

High-risk examples:

- `broadcast_findings`: `permission=approve`, external channel write.
- `circuit_breaker_escalate`: `permission=approve`, external escalation.
- `drug_price_merge_country`: `permission=approve`, warehouse country replacement.
- `drug_price_bootstrap_warehouse`: `permission=approve`, destructive warehouse rebuild.

## Routing Rule

Agents should prefer the narrowest safe tool:

1. Read local context before external search when the answer is likely in memory.
2. Use read-only domain tools before export or staged maintenance.
3. Use `notify` tools only when the user expects an artifact or maintenance step.
4. Never auto-run `approve` tools from chat; explain the approval requirement.
