# Article Ingest Pipeline — Design Proposal

Status: **Decided v1** — ready for phase planning (2026-04-29). Author:
collaborative — Lamar + Claude. All OPEN-N marked **DECIDED** below; the
recommended answers were accepted as-is.
Scope: a structured workflow for taking an uploaded policy document into the
graph as entities, relations, problems, and solutions, with completeness
verification, deduplication against existing problems, and reverse-matching
of new articles to old unresolved problems.

Next step: `/gsd-plan-phase article-ingest-mvp` to break v1 into executable
tasks.

---

## 1. Why this is harder than a single prompt

Today the agent's system prompt (`backend/src/bot050/agents/system_prompt.py`)
includes the "四件套" rule and `add_issue` tool. That gets us **single-pass
extraction**. It cannot guarantee:

| Requirement | Why a single prompt fails |
|---|---|
| All problems in the article are surfaced | LLMs satisfice — they extract until they "feel" done. A 30-page policy review with 12 distinct problems often comes back with 4-6. |
| Extracted problems aren't duplicates of ones already in the scene | The agent only sees the snapshot summary (counts + label list); fuzzy semantic matches across paraphrases don't get caught. Result: `保司专业能力不足` and `保险公司缺乏专业团队` both end up as separate issues. |
| New articles get linked to old problems they describe | The agent has no incentive to scan the existing problem list and ask "does this new doc address any of these?" |
| Multi-source provenance accumulates | When two articles describe the same problem, today only the first source becomes the issue's `source_doc_ids` entry. The second pass would create a duplicate issue rather than appending to citations. |

Each gap needs its own *stage* with its own evaluation criterion. Hence: a
pipeline.

---

## 2. Pipeline overview

```
upload doc ──► [A] structured extraction
                  │
                  ▼
              [B] completeness loop  ─── stop when no new items found
                  │
                  ▼
              [C] dedup + merge       ─── per candidate problem:
                  │                         high sim → merge as 2nd source
                  │                         mid sim  → ask user
                  │                         low sim  → new issue
                  ▼
              [D] reverse match       ─── for each open issue in scene,
                  │                         check if new doc proposes a fix
                  ▼
              draft session sandbox   ─── all writes are agent-drafts;
                                          user reviews + commits via chat
```

Each stage is a discrete LLM call (or set of calls) with structured I/O.
Failures in one stage don't poison the next — the user sees a partial result
and can re-run.

All writes route through the existing **agent draft sandbox** (`commit_drafts`
/ `discard_drafts`). Nothing hits the live graph until the user clicks
commit. This preserves the "preview then accept" UX users already expect.

---

## 3. Stage A — Structured extraction

**Goal:** turn one document into validated JSON: `{entities, relations, issues, solutions}`.

**Inputs:**
- `doc_id` (already-uploaded attachment)
- `scene_id` (where to draft)
- Document text (extracted via existing pipeline; PDF/DOCX/MD all converted upstream)
- Existing scene snapshot (entities, relations, issues — minimal labels only) so the agent can write `anchored_entity_ids` against real ids

**Substeps (each is a separate LLM call with strict schema):**

1. `extract_entities` — actors + instruments + platforms. Schema: `[{label, node_kind, actor_type?, description_short, citations}]`
2. `extract_relations` — interactions between extracted/existing entities. Schema: `[{src_label, dst_label, label, interaction_type, direction, citations}]`
3. `extract_issues` — problems with the four-piece set already in the prompt. Schema: `[{label, severity, description, anchored_entity_labels, anchored_relation_labels, resolution_notes_in_doc, citations}]`
4. `extract_solutions` — proposed fixes the article advances. Schema: `[{label, description, addresses_issue_labels, source_quote, citations}]`

**Why labels not ids in the intermediate JSON:** the agent thinks in
labels; mapping label → id is a deterministic post-step (use
`find_by_label_or_alias`, prompt the agent for disambiguation when
multiple matches).

**Output:** a single JSON file in `data/ingest_runs/<run_id>/extracted.json`,
not yet written to drafts. This is the audit log Stage B reads.

**Validation gate:** Pydantic models reject any item missing required fields.
Agent gets one retry with the validation error in-context.

---

## 4. Stage B — Completeness loop

**Goal:** prove no problem in the article was missed.

**The cheap version (recommended for v1):** run two extra extraction passes
with different framings, then take the union.

```
pass 1: "extract problems from this article" (Stage A output)
pass 2: "extract problems described in this article that affect [actor type 1]"
pass 3: "extract problems described in this article that affect [actor type 2]"
merge:  union by semantic similarity (same dedup logic as Stage C, applied
        within the run)
```

**The expensive version (v2):** self-critique loop —

```
loop:
  give the agent the article + its current extracted problem list
  ask: "List any problem in the article that is NOT in this list."
  if the response is empty → stop
  else → append, re-ask
  cap at 3 iterations to avoid runaway
```

**OPEN-1 — DECIDED:** Stage B is **deferred to v2 entirely.** v1 ships
Stage A only (single pass) and accepts the satisficing limit. Rationale:
let real ingest data tell us how often problems get missed before paying
the multi-call cost. When Stage B does land in v2, use the cheap (multi-
framing union) variant first; self-critique is a v2.5 toggle.

**OPEN-2 — DECIDED:** Top-3 by entity count in the active scene, derived
from `EntitiesRepo.list_alive` filtered to the scene. v2 concern only —
not active in v1.

---

## 5. Stage C — Dedup and merge

**Goal:** for each newly extracted problem, decide if it's a new issue or a
restatement of an existing one. If existing — append the new doc as a
**second source** rather than creating a duplicate.

### 5.1 Similarity signal

**Option C-1 (embedding):** add an `embedding` column on the `issues` table
(mirrors what entities already have). Compare via cosine similarity using
the same provider as the rest of the system.

- Pro: fast, deterministic, doesn't burn LLM tokens per comparison.
- Con: schema migration; embedding generation needs a backfill task for existing issues.

**Option C-2 (LLM-as-judge):** for each new candidate, send N existing issue labels + descriptions and ask "is this candidate the same as any of these? If so, which?".

- Pro: no schema change, captures nuance better than vector cos-sim.
- Con: O(new × existing) calls; expensive at scale; non-deterministic.

**OPEN-3 — DECIDED:** **C-1 (embedding).** Adds `issues.embedding BLOB`
column mirroring `entities.embedding`. Backfill existing issues in a
one-shot migration script. Embed on `add_issue` / `update_issue` (label +
description concatenated) going forward.

### 5.2 Threshold zones

```
sim ≥ 0.92 → AUTO-MERGE: append doc_id to existing issue.source_doc_ids,
                          extend issue.citations with new ones,
                          append a line to resolution_notes if the new
                          article describes a fix the old issue lacked.
                          Log the merge in the draft session so the user
                          can review it on commit.

0.78 ≤ sim < 0.92 → ASK: emit a `merge_candidate` event in the agent
                         draft stream. The chat panel surfaces it as a
                         user-facing card: "Looks like this is the
                         same as [existing issue]. Merge or create new?"
                         Block on user click before proceeding to next
                         candidate.

sim < 0.78 → NEW: create a fresh issue draft.
```

**OPEN-4 — DECIDED:** Ship with **0.92 / 0.78** as v1 defaults. Every
candidate's sim score is logged into the per-run audit file
(`data/ingest_runs/<run_id>/sim_scores.jsonl`) so we can recalibrate
once we have ~50 real ingests. Thresholds live in `bot050/config.py` —
tunable without redeploy.

### 5.3 What "second source" means in the data model

Issue model already supports the multi-source case:

```python
source_doc_ids: list[str]      # ← append second doc_id here
source_refs: list[str]
citations: list[Citation]      # ← extend with new sentence-level cites
```

So **no schema change is needed for multi-source** at the issue level. The
merge is a list-extend operation.

For the resolution side: `resolution_notes` is a single string. To preserve
provenance ("this fix idea came from doc B, not doc A"), we either:

- Append with a delimiter: `"[from doc-A] ... \n\n[from doc-B] ..."`
- Or wire up the **Solution** table (which has its own `source_doc_ids` +
  `citations`) and use multiple Solution rows per Issue.

**OPEN-5 — DECIDED:** **Switch to Solutions** as the canonical store for
resolution proposals. v1 work items:
- Wire `/api/issues/{id}/solutions` GET (list by issue) + `/api/solutions`
  POST/PATCH/DELETE in a new `routes/solutions.py`.
- Frontend: `loadSolutionsForIssue(issueId)` in store; `IssuePreview` shows
  Solution cards (label + description + citations + source docs) below the
  per-issue `resolution_notes` block.
- Keep `resolution_notes` as a free-form scratchpad for the user; do not
  remove. It coexists with structured Solutions.

---

## 6. Stage D — Reverse match (new article → old problems)

**Goal:** when a new article enters the scene, scan existing **open** issues
to see if the article describes a fix that wasn't there before.

**Mechanism:**

```
for each issue in scene where status == "open":
    skip if issue.id was just merged in Stage C (already handled)
    prompt: "Here is a new article. Here is an existing problem
             [label + description + citations from old article].
             Does this new article propose, evaluate, or report a
             fix for this problem? If yes, extract the fix as a
             Solution candidate. If no, return null."
    if not null:
        create a Solution draft anchored to issue.id
```

**OPEN-6 — DECIDED (v2):** Embedding pre-filter. Compute article summary
embedding once, take top-K (K=10) most-similar open issues by cosine sim,
then run the LLM check only on those. Reuses Stage C infra. Stage D not
in v1.

**OPEN-7 — DECIDED (v2):** Conservative system prompt with explicit
"default to null" framing + `is_high_confidence: bool` on every Stage D
solution candidate. Drafts go through the existing sandbox so the user
can discard noise in bulk. Stage D not in v1.

---

## 7. Skill architecture: global vs scene-scoped

The user asked: should this be a "global skill" or "per-scene independent"?

**My answer: skill code is global, invocation is scene-scoped.**

- The skill itself is one implementation living in
  `backend/src/bot050/agents/skills/article_ingest.py` (new file). It's
  importable, version-controlled, shared across scenes.
- Every invocation takes `scene_id` and `doc_id` as required arguments. All
  drafts are written to `agent_messages` / `entities` / `issues` /
  `solutions` rows tagged with that `scene_id` (issues are already scene-
  scoped; entities are global but only become "visible" to the scene via
  relations or anchors per the `list_entities` filter we just fixed).
- **Cross-scene contamination is structurally prevented:** the skill never
  sees other scenes' issues; the dedup search in Stage C is scoped to
  `IssuesRepo.list_by_scene(scene_id)`.

**OPEN-8 — DECIDED:** **Out of scope for v1.** Cross-scene issue
promotion deferred. As a stop-gap, scene-scoped issues can carry a
`tags: ["__global:<key>"]` convention so a future v2 promotion task
has something to migrate from. v1 ships with no enforcement of the tag
convention — opt-in only.

---

## 8. Where the skill plugs into the existing agent

We do NOT rewrite the agent. The skill is a **structured tool the agent
can call**, not a replacement for it.

```
user: "Ingest the attached PDF on 普惠保 reform into this scene."
   ↓
agent (existing chat path):
   - sees the doc attached
   - calls tool: ingest_article(doc_id=..., scene_id=...)
       ↓
   - the tool runs Stages A–D as a single backend job, streaming progress
     events back into the chat as `tool_progress` messages
       ↓
   - tool returns a summary: "Extracted 12 entities, 8 issues (3 merged
     with existing, 1 needs your decision), 4 solutions, 2 reverse-matches
     to existing open issues. Click Commit to apply, Discard to throw away."
   ↓
agent surfaces the summary and the merge_candidate cards
```

The skill is a **transactional unit** from the agent's POV: one call, one
summary, one batch of drafts. The agent does not orchestrate Stages A–D
turn-by-turn — that would explode chat history and let the agent "lose its
place." Stages run inside the tool implementation.

---

## 9. Data model deltas — minimum viable

| Change | Required for | Migration cost |
|---|---|---|
| `issues.embedding BLOB` | Stage C (option C-1) | Low — mirror entities.embedding column. Backfill optional (only for issues created before the column existed; new ones embed on creation). |
| `/api/issues/{id}/solutions` GET + `/api/solutions/{id}` PATCH | Stage C (option for multi-source resolutions), Stage D | Low — wire existing `SolutionsRepo` methods into a router file. ~50 lines. |
| Frontend store: load solutions per issue | IssuePreview drawer can show multiple solution cards | Medium — wire `loadSolutionsForIssue(issueId)` into the store, add to scene-graph load path. |

No other schema changes needed for v1. The flexibility is already in the
Issue / Solution / Citation models.

---

## 10. v1 vs v2

### v1 (MVP, ~1 phase of work)

- Stage A (structured extraction with schema-validated JSON, single pass)
- Stage C with embedding-based dedup and the three threshold zones
- `merge_candidate` UI card in chat for ASK-zone matches
- `issues.embedding` column + backfill migration
- Solutions exposed via API + frontend store

**Skip in v1:**
- Stage B (completeness loop) — accept the satisficing limit; rely on the user re-running ingest with a different framing if they suspect missing problems
- Stage D (reverse match) — issues stay un-linked to new articles unless the user manually anchors them
- Cross-scene global problem library

### v2 (after v1 ships and we've seen real ingests)

- Stage B with multi-framing union
- Stage D with embedding pre-filter + LLM check
- Self-critique completeness loop as opt-in
- Calibrated thresholds based on collected sim scores
- Cross-scene issue promotion

---

## 11. What the user needs to decide before code starts

Concrete answers to OPEN-1 through OPEN-8 above, plus:

- **OPEN-9 — DECIDED:** **Manual button.** A "📥 入库到图谱" action
  next to each attachment in the file panel; clicking it kicks off the
  ingest job. Auto-run on upload is rejected — the user often attaches
  reference material that should not become a graph source.

- **OPEN-10 — DECIDED:** **Per-run reproducibility log.** Every run gets
  `data/ingest_runs/<run_id>/{extracted.json, sim_scores.jsonl,
  prompts.jsonl, summary.md}`. The existing draft sandbox's "discard all"
  remains the recovery path. The audit log is keep-forever for now;
  retention policy is a v2 concern.

- **OPEN-11 — DECIDED:** **Hard cap of $1.00 per run** (configurable in
  `bot050/config.py`). The Stage runner tracks cumulative input + output
  tokens across all stages and aborts (with a partial-results write to
  the run log) if the cap is hit. Failure surfaces as a chat-panel
  notice telling the user to either raise the cap or split the document.

---

## 12. Test plan (when code starts)

For each stage, the test is structural — does the JSON validate, does the
draft session contain expected counts — not semantic. Semantic correctness
is judged by the user on review.

```
test_stage_a_extracts_required_fields
test_stage_a_retries_on_validation_error
test_stage_c_auto_merges_above_threshold
test_stage_c_emits_merge_candidate_in_zone
test_stage_c_creates_new_below_threshold
test_full_pipeline_writes_to_draft_sandbox_only
test_full_pipeline_summary_counts_match_drafts
```

Plus a manual evaluation harness: a fixture set of 3-5 already-ingested
articles with a "gold" label set; re-run the pipeline and compute
precision/recall on issue extraction.

---

## 13. Next step

All OPEN-N decided (2026-04-29). Run:

```
/gsd-plan-phase article-ingest-mvp
```

The planner should consume Sections 3, 5, 9, 10, and the DECIDED notes
to produce executable tasks. Recommended task ordering:

1. DB migration: `issues.embedding BLOB` + backfill script
2. New router: `/api/issues/{id}/solutions` GET + `/api/solutions` POST/PATCH/DELETE
3. Frontend store: `solutionsByIssue` map + `loadSolutionsForIssue` action
4. `IssuePreview` extension: render Solution cards
5. Backend: `bot050/agents/skills/article_ingest.py` Stage A + Stage C + audit log
6. Agent tool registration + `system_prompt.py` update referencing `ingest_article`
7. Frontend: "📥 入库到图谱" button + `merge_candidate` chat card
8. Token budget enforcement + abort path
9. Tests per Section 12 + manual eval harness with 3-5 fixture articles
