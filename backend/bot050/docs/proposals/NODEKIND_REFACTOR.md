# NodeKind Refactor — Proposal

**Status**: DRAFT (planning only — not yet implemented)
**Authors**: BOT050 maintainers
**Last updated**: 2026-04-28
**Cross-refs**:
- `docs/PHASE_D_HANDOFF.md` §D (deferred decision)
- Auto-memory `project_bot050_node_kind_deferred.md`
- Slice L.2 (parent/child consistency invariant)
- Slice O (just-shipped `media` actor_type — incremental fix that does NOT supersede this proposal)

---

## 1. Why we need this

Today every node carries a single category axis: `actor_type` ∈ {government, payer, provider, supplier, patient, intermediary, platform, association, charity, instrument, media, other}.

Two of those values aren't actually actors:

- **`instrument`** — 政策工具/保险产品/专项项目 (惠民保, 创新药目录, 慈善援助项目). These are *things actors create or use*, not actors themselves. They have no agency, can't initiate a relation, and they conceptually belong to a different ontology layer (artifact / instrument / object).
- **`platform`** — 数字平台/基础设施 (处方流转平台, 统一支付结算平台, 追溯码体系). Borderline. Some platforms have operators (which are actors), some are pure infrastructure. We currently flatten both.

This bleeds into every part of the system:

- **Agent vocabulary**: the LLM is told 11 types are "actors" when 1-2 of them aren't, blurring its mental model and producing weird relations like `instrument → money_flow → patient` (an instrument doesn't pay money, a payer using that instrument does).
- **Canvas visuals**: instruments get a color and an icon as if they were peers of `government` — visually misleading.
- **L.2 invariant** (parent/child kind consistency, see Slice L.2): the invariant is correct for actors-within-actors but accidentally allows `government` parent → `instrument` child if both are tagged loosely. Today we enforce only `actor_type` equality, which silently treats `instrument == instrument` as a valid containment when conceptually it shouldn't be (a 政策工具 doesn't "contain" sub-instruments — it's a leaf artifact).

The clean fix: split the category axis into two — `node_kind` (the ontology layer) and `actor_type` (the actor sub-category, only meaningful when `node_kind = actor`).

## 2. Proposed schema

### 2.1 New axis

```python
class NodeKind(str, Enum):
    ACTOR = "actor"
    INSTRUMENT = "instrument"   # 政策工具 / 保险产品 / 专项项目
    PLATFORM = "platform"       # 数字平台 / 基础设施
```

Three kinds is enough for the current data. We can add `event` or `concept` later if needed; not now.

### 2.2 Field changes on `entities`

| Field | Before | After |
|---|---|---|
| `node_kind` | _(does not exist)_ | `VARCHAR DEFAULT 'actor'` (NodeKind value) |
| `actor_type` | required, 12 values | required only when `node_kind = actor`; restricted to {government, payer, provider, supplier, patient, intermediary, association, charity, media, other} |
| `secondary_actor_types` | unchanged | unchanged — but only valid when `node_kind = actor` |

`instrument` and `platform` are removed from the actor_type vocabulary and become NodeKind values.

### 2.3 Why an additive `node_kind` column instead of replacing `actor_type`

- **Backwards compat during migration**: every existing `instrument` row gets `node_kind = 'instrument'` and `actor_type = 'other'` (or NULL — TBD), but old code that reads `actor_type` won't crash mid-migration.
- **Clean rollback**: if the refactor regresses something, dropping the `node_kind` column and reverting the migration is straightforward.
- **Pareto**: most entities are actors. `node_kind` defaults to `actor` and the existing behavior is preserved for the common case.

## 3. Migration plan

Strict ordering — each step must compile/test green before the next starts.

### Step 1: Backend types layer

- `backend/src/bot050/persistence/types.py` — add `NodeKind` enum
- Re-export from `bot050/persistence/__init__.py` for repo-level imports

### Step 2: DB migration

- `0028_entities_node_kind.sql` — `ALTER TABLE entities ADD COLUMN node_kind VARCHAR DEFAULT 'actor'; UPDATE entities SET node_kind = 'actor' WHERE node_kind IS NULL;` (split, per the DuckDB ALTER+UPDATE bug we already worked around in 0023/0024/0025/0026).
- `0029_backfill_instrument_platform_kinds.sql` — `UPDATE entities SET node_kind = 'instrument', actor_type = 'other' WHERE actor_type = 'instrument';` and same for `platform`. **Open question**: do we keep `platform` as a NodeKind, or recognize that some platforms (e.g. 阿里健康) have an operating actor and split per-row? See §9.
- `0030_drop_instrument_platform_actor_types.sql` — remove the two from `actor_types` table seed (delete the rows). Has a precondition: no entities still hold those values (the previous migration ensures that).

### Step 3: Pydantic models

- `Entity` model gains `node_kind: NodeKind = NodeKind.ACTOR`
- `EntityCreate` / `EntityUpdate` accept it; validation rule: `actor_type ∈ ACTOR_VOCAB iff node_kind == ACTOR`

### Step 4: Repository

- `EntitiesRepo._COPY_FIELDS` += `node_kind`
- `insert()` / `update()` thread it through
- DTO mapping in `tests/backend/persistence/test_entities_repo.py` updated

### Step 5: API schemas + routes

- `EntityCreate` / `EntityUpdate` / `EntityRead` add `node_kind`
- `routes/entities.py` `_validate_actor_type_kind_combo()` — new helper that asserts the combo is consistent
- OpenAPI regen → frontend types regen via `frontend/scripts/gen-types.sh`

### Step 6: Agent tools

- `write.py` `_NodeKindLit = Literal["actor", "instrument", "platform"]`
- `_AddEntityInput` / `_UpdateEntityInput` add `node_kind`
- `_validate_kind_consistency` (Slice L.2) extended: parent/child must match `node_kind` first, then `actor_type` within `node_kind == actor`. Cross-kind containment is rejected with the same "either re-classify or drop link" error message.

### Step 7: System prompts

- `system_prompt.py`: explain the two-axis model. The Agent should choose `node_kind` first ("Is this a person/org with agency? actor. A policy/product? instrument. Pure infrastructure? platform."), then `actor_type` only if actor.
- `llm/prompts.py`: same teaching for the scene-init extraction prompt.

### Step 8: Frontend types + visuals

- `frontend/src/store/types.ts` (or wherever `Entity` is) gains `node_kind: "actor" | "instrument" | "platform"`
- `canvas/visuals.ts` — branch on `node_kind`:
  - `actor` → existing `ACTOR_VISUAL` lookup
  - `instrument` → new `INSTRUMENT_VISUAL` (single shape, e.g. document icon, neutral teal)
  - `platform` → new `PLATFORM_VISUAL` (single shape, server icon, neutral cyan)
- `PolicyNode.tsx` — header chip shows `node_kind` label PLUS `actor_type` when actor
- `PropertyEditor.tsx` — add `node_kind` selector at top; `actor_type` selector hides when `node_kind != actor`
- `layout.ts` — `ACTOR_TYPE_COLUMN_ORDER` becomes a 2-tier sort: by kind first, then within actors by current order

### Step 9: Tests

- `tests/backend/persistence/test_models.py` — `node_kind` validation, default, combo rules
- `tests/backend/persistence/test_migrations.py` — 0028 / 0029 / 0030 fixtures
- `tests/backend/agents/test_write_tools.py` — Slice L.2 cross-kind rejection
- `tests/backend/api/test_entities.py` — combo validation in API layer
- `frontend/src/canvas/__tests__/visuals.test.ts` — node_kind branches

### Step 10: Live data backfill audit

After the migration runs, the existing `data/graph.duckdb`:

- 商业保险支付场景2: 6 entities currently `actor_type = instrument` → become `node_kind = instrument`
- Same scene: 5 entities currently `actor_type = platform` → become `node_kind = platform`

Spot-check each post-migration entity to confirm the auto-classification is right; some "platform" entries may actually be operating organizations and need `node_kind = actor` + `actor_type = supplier/provider`.

## 4. L.2 invariant (extended form)

**Today** (Slice L.2):
> A parent entity and every entity in its `sub_entity_ids` MUST share the same `actor_type`.

**After this refactor**:
> A parent entity and every entity in its `sub_entity_ids` MUST share the same `node_kind`. When `node_kind == 'actor'`, they MUST additionally share the same `actor_type`.

Cross-kind containment (e.g. a hospital `actor` containing an instrument `instrument`) is rejected. The relation between an actor and an instrument it uses is a `relation`, not a parent/child link. The error message in `_validate_kind_consistency` already nudges the user this direction; we just need to add the kind axis to the comparison.

## 5. Risks

| Risk | Mitigation |
|---|---|
| Mid-migration crashes if `node_kind` column added but Pydantic model not yet updated | Strict step ordering (§3); keep DB and code on the same SHA |
| LLM agent still emits `actor_type = instrument` after prompt change | Validation at API layer rejects the combo with a clear error; agent retries via existing tool-call error loop |
| Frontend types desync until codegen runs | Document the order: backend → openapi → frontend types → frontend code |
| Live data has ambiguous "platform" entries that aren't pure platforms | Step 10 manual spot-check; treat as data-quality fix, not auto-migration |
| Backfill `actor_type` for instrument/platform rows is set to `other` and that pollutes other queries | Set to NULL instead; tighten the query/UI to skip null actor_type when node_kind != actor |

## 6. Rollback

Each migration step is independently revertible:

1. If 0028 (column add) lands but 0029 (backfill) fails → leave `node_kind = 'actor'` for everything; `actor_type = 'instrument'/'platform'` still works as before. No data loss.
2. If 0029 lands but 0030 (vocab drop) fails → instruments/platforms have correct `node_kind` but the old actor_type vocab still exists. Harmless but slightly confusing.
3. If 0030 lands and we need to revert → re-add the seeds with another migration; backfill instruments back to `actor_type = 'instrument'`.

The `node_kind` column itself is never dropped once added; rollback would manually reset values, not the schema.

## 7. Out-of-scope (future)

- **Edge kinds for cross-kind links** — `actor —uses→ instrument`, `actor —operates→ platform`. Could become `interaction_type = "uses_instrument"` etc. Defer until we see what relations end up linking actors↔instruments in real scenes.
- **Per-kind relation rules** — should an instrument be allowed on the LHS of a `money_flow`? Probably not. Could enforce, but YAGNI.
- **NodeKind-aware layout** — separate columns/rows for instruments vs actors on the canvas. Visually nicer, big rewrite of `layout.ts`. Defer.
- **NodeKind for groups** — currently groups are typed only by `semantic_type`. Could add a kind axis for "actor-only group" vs "mixed". Not needed yet.

## 8. Effort estimate

- Backend (steps 1-6, 9): ~6-10 hours including tests
- Frontend (step 8): ~3-4 hours
- Live data audit (step 10): ~1 hour interactive
- System prompt iteration (step 7): ~2 hours of prompt-eval cycles

Total: ~1-2 days of focused work. Single contributor. No parallelism needed; the steps are intrinsically sequential.

## 9. Resolved questions (user sign-off 2026-04-28)

1. **Is `platform` really a kind?** → **YES — independent kind.** All current `actor_type = platform` rows migrate to `node_kind = platform`. Organization-style platforms (e.g. 阿里健康) get re-classified per-row during step 10's manual audit if they're really actors with operating presence; no automatic split.

2. **What does `actor_type` become when `node_kind != actor`?** → **`'other'`.** Keeps the column NOT NULL, no schema change needed, simpler agent code. Queries that group by actor_type must filter on `node_kind = 'actor'` to be meaningful — that's documented as the new convention.

3. **Drop or keep old `instrument`/`platform` rows in `actor_types` seed?** → **Keep, mark `is_builtin = FALSE`.** Backward compatible with user-imported data still using the old vocabulary; the LLM/agent literal types still drop them so the agent won't produce new ones.

4. **One tool or two for write operations?** → **Two.** `add_entity` keeps actors only (its `actor_type` Literal shrinks to actor-only values). New `add_artifact` tool handles `node_kind ∈ {instrument, platform}` with no `actor_type` parameter (set to `'other'` server-side). Same split for `update_entity` / `update_artifact`. `link_sub_entity` stays unified but enforces the L.2 invariant (kinds must match).

---

## Decision log

| Date | Decision | Rationale |
|---|---|---|
| 2026-04-28 | Plan drafted, no code yet | Phase D wrap-up done; need explicit sign-off before refactor since it touches DB + agent + prompts + frontend simultaneously |
| 2026-04-28 | Slice O (`media` actor_type) shipped as incremental fix | Doesn't conflict with this refactor — `media` will live in the actor kind regardless |
| 2026-04-28 | All 4 §9 questions resolved by user | platform=kind / actor_type='other' for non-actors / keep old seeds non-builtin / split write tools |
