# BOT003 `web/` — agent notes

## Cross-country price comparability

Human-facing UI does **not** surface price-type labels. For automation and coding agents, the canonical machine-readable taxonomy lives in:

- `src/lib/priceSemantics.ts` — `PriceKind`（中文四类：`支付基准` / `出厂价` / `零售价` / `挂网价`）、`PRICE_COLUMN_TAXONOMY`、`COMPARABLE_GROUP_HINTS`、`PRICE_SEMANTICS_DOC_VERSION`（中国仅映射 `CN_listing_price` → `挂网价`）

Upstream definitions are implemented in `backend/bot001/etl/price_policy_fact_*.py` (washed `002_<CC>.csv` schemas).

Only compare prices when **country**, **source column**, and **`PriceKind`** align; harmonize billing unit vs pack before merging panels.

## Information Release Center（信息发布中心 / 铃铛）

The top-right **bell** opens the **Information Release Center** (`topnav.notifications` in `i18n.tsx`). The feed is loaded at runtime from **`public/information-release-center.json`** (served at the site root as `/information-release-center.json`; respects Vite `base`). `GlobalTopBar` in `src/App.tsx` only fetches and renders; **do not** reintroduce an inline notifications array for product updates.

**Agent rule:** Any frontend change that ships **user-visible** behavior, data milestones, or policy UX should include an **Information Release Center push** in the same PR: **append or edit an object in the `items` array** in `web/public/information-release-center.json` (shape: `id`, `type` `system`|`user`, `title`, `message`, `time`, `read`). Optional top-level `feedVersion` string is for humans/CI only. Parsing helpers and URL builder: `src/lib/informationReleaseCenter.ts`.

## Agentic Experts (BOT100 chat)

The web **Agentic Experts** panel talks to `backend/bot100/src/bot100/server/chat_server.py`. The server **injects a fresh runtime clock block** into the **system prompt on every agentic turn** (UTC + server local ISO timestamps) so the model always knows “now” for dated policy and recency questions — do not strip this in the backend unless you replace it with an equivalent contract.

OpenAI-compatible providers require **Chat Completions–shaped** tool follow-ups. The harness maps Anthropic-style `tool_use` / `tool_result` blocks in `harness/llm_provider.py` (`normalize_messages_for_openai_chat_api`); if you add a new chat path, reuse that mapping or tool rounds will fail after the first `web_search`.

## Price Database shell (UI)

Explorer, Class Compare, and Cross-Country Comparator live as **horizontal sub-tabs** under **Price Database** in the **fixed top bar**, which is shown **only when the main module is Price Database** (`activeModule === 'pricing'`). Archive and Agents use the sidebar only for that level; tab order and `/api/*` routes: `src/lib/priceDatabaseTabs.ts`.
