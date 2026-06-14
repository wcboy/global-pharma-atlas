# BOT003 Full Lint Debt Handoff And Spec Plan

> **For the next Codex session:** start directly from this file. The goal is to make the BOT003 web workspace pass full-repo lint without changing user-visible behavior.

**Goal:** Clear the current BOT003 `web/` full-repo ESLint debt while preserving existing behavior and the green test/build/typecheck state.

**Current Branch / Workspace:** `BOT003`, branch observed as `feature/bot050-hyperextract-borrow`.

**Important Context:**
- The worktree is already dirty from the prior maintenance pass. Do not revert unrelated user or previous-agent changes.
- The previous pass made these gates green:
  - `.venv/bin/python -m pytest tests -q` -> `99 passed`
  - `cd web && npm test -- --run` -> `53 passed`, `362 tests passed`
  - `cd web && npm run typecheck` -> passed
  - `cd web && npm run build` -> passed, with only Vite large chunk warnings
  - `git diff --check` -> passed
- Full lint still fails and is the target of this handoff:
  - `cd web && npm run lint`
  - Last measured status: `36` files, `48` errors, `16` warnings.

---

## Completion Criteria

The next session is complete only when all of these pass from the current BOT003 checkout:

```bash
cd "<repo-root>/web"
npm run lint
npx eslint . --max-warnings=0
npm run typecheck
npm test -- --run
npm run build

cd "<repo-root>"
.venv/bin/python -m pytest tests -q
git diff --check
```

Also run GitNexus scope review before final:

```text
mcp__gitnexus__.detect_changes(repo="BOT003", scope="all")
```

The final answer should report:
- lint count is zero errors / zero warnings,
- all verification commands above,
- any files intentionally split for lint hygiene,
- any residual risks if a command could not be run.

---

## Starting Lint Inventory

Last full lint summary:

| Rule | Count | Risk |
|---|---:|---|
| `react-hooks/set-state-in-effect` | 17 errors | Medium. May alter render/reset timing if fixed carelessly. |
| `react-refresh/only-export-components` | 13 errors | Low-medium. Usually file splits and import rewires. |
| `@typescript-eslint/no-explicit-any` | 9 errors | Low-medium. Must avoid fake types that hide real shape drift. |
| `react-hooks/exhaustive-deps` | 14 warnings | Medium. Adding dependencies may cause extra requests or loops. |
| `prefer-const` | 4 errors | Low. Mechanical. |
| `react-hooks/globals` | 2 errors | Low. Test probe capture pattern. |
| `react-hooks/refs` | 1 error | Medium. Sigma interaction callback ref update. |
| `react-hooks/immutability` | 1 error | Low-medium. Archive download navigation path. |
| `@typescript-eslint/no-unused-vars` | 1 error | Low. Mechanical. |

Highest-count files from the last run:

| File | Issues |
|---|---|
| `src/components/comparator/PricingTable.tsx` | 6 warnings |
| `src/components/classcompare/ClassCompareModule.tsx` | 3 errors, 2 warnings |
| `src/bot050/canvas/sigmaCameraFit.ts` | 4 errors |
| `src/components/CountryWidgets.tsx` | 2 errors, 2 warnings |
| `src/components/ChinaProvinceMapWidget.tsx` | 3 errors |
| `src/components/DataPivotExplorer.tsx` | 3 errors |
| `src/components/archive/PipelinePanel.tsx` | 3 errors |
| `src/lib/ComparatorContext.tsx` | 2 errors, 1 warning |

Use a fresh JSON snapshot before editing:

```bash
cd "<repo-root>/web"
npx eslint . --format json > /tmp/bot003-eslint.json
node - <<'NODE'
const fs = require("fs");
const data = JSON.parse(fs.readFileSync("/tmp/bot003-eslint.json", "utf8"));
const byRule = new Map();
let files = 0, errors = 0, warnings = 0;
for (const f of data) {
  if (!f.errorCount && !f.warningCount) continue;
  files += 1;
  errors += f.errorCount;
  warnings += f.warningCount;
  for (const m of f.messages) {
    const key = m.ruleId || "fatal";
    const row = byRule.get(key) || { count: 0, errors: 0, warnings: 0 };
    row.count += 1;
    if (m.severity === 2) row.errors += 1;
    else row.warnings += 1;
    byRule.set(key, row);
  }
}
console.log({ files, errors, warnings });
console.table([...byRule.entries()].map(([rule, v]) => ({ rule, ...v })).sort((a, b) => b.count - a.count));
NODE
```

---

## Spec

### Non-Goals

- Do not redesign BOT003/BOT050/BOT100 UI flows.
- Do not change API contracts.
- Do not convert lint fixes into broad component rewrites.
- Do not suppress rules globally to get a green lint result.
- Do not delete tests to reduce lint debt.
- Do not revert prior changes in the dirty worktree unless a line is clearly your own broken edit and you understand the diff.

### Acceptable Fix Types

- Extract non-component exports from `.tsx` component files into focused `.ts` helper files.
- Replace `any` with local structural types based on the actual consumed fields.
- Move synchronous reset state out of effects into event handlers, derived render state, keyed remounts, or async callbacks.
- For data-loading effects, preserve fetch timing and cancellation semantics.
- For `exhaustive-deps`, prefer stable query strings / memoized inputs over adding large mutable objects directly.
- For tests, replace render-time outer-variable assignment probes with callback/effect based capture or `useRef` within a test component.

### Required Safety Checks

- Run `npm run typecheck` after every batch that changes types or imports.
- Run focused tests for touched areas before the full suite.
- Keep `npm test -- --run` and `npm run build` green at the end.
- If fixing hooks changes fetch timing, check the affected component has at least one existing test or manually inspect the behavior path.

---

## Plan

### Phase 0: Baseline And Scope Lock

**Files:** no code edits.

- [ ] Run the JSON lint inventory command above and save the updated summary in your working notes.
- [ ] Run `git status --short` and identify untracked/modified files before editing.
- [ ] Run `mcp__gitnexus__.detect_changes(repo="BOT003", scope="all")` to capture the starting affected-flow list.
- [ ] For any symbol you plan to edit in a function/class/method, run `mcp__gitnexus__.impact` first as required by `BOT003/AGENTS.md`.

Expected result: you know whether the lint count drifted from `48 errors / 16 warnings` and can avoid editing outside the lint target.

### Phase 1: Mechanical Low-Risk Fixes

**Likely files:**
- `web/src/bot050/canvas/sigmaCameraFit.ts`
- `web/src/components/archive/PipelinePanel.tsx`
- `web/src/lib/api.ts`
- `web/src/types/echarts-for-react.d.ts`
- Other files flagged only by `prefer-const`, unused vars, or simple explicit `any`.

- [ ] Fix `prefer-const` in `sigmaCameraFit.ts`.
- [ ] Remove unused vars such as unused catch parameters.
- [ ] Replace trivial `any` with `unknown`, `Record<string, unknown>`, or small local interfaces.
- [ ] Remove unused eslint-disable comments only after confirming the rule no longer triggers.
- [ ] Run:

```bash
cd "<repo-root>/web"
npm run typecheck
npx eslint src/bot050/canvas/sigmaCameraFit.ts src/components/archive/PipelinePanel.tsx src/lib/api.ts src/types/echarts-for-react.d.ts
```

Expected result: typecheck passes and the touched mechanical files have no lint output.

### Phase 2: Fast Refresh Splits

**Likely files:**
- `web/src/bot050/auth/sessionContext.tsx`
- `web/src/bot050/canvas/PolicyEdge.tsx`
- `web/src/bot050/citations/DocumentViewer.tsx`
- `web/src/bot050/components/DeleteConfirmBridge.tsx`
- `web/src/bot050/context/ApiContext.tsx`
- `web/src/bot050/context/StoreContext.tsx`
- `web/src/components/ui/CountryBadge.tsx`
- `web/src/lib/ComparatorContext.tsx`
- `web/src/lib/DrugContext.tsx`
- `web/src/lib/i18n.tsx`

Pattern:
- Component files should export React components only.
- Move constants, hooks, context objects, helper functions, and non-component types into sibling `.ts` files.
- Update imports rather than leaving re-export barrels inside `.tsx` files if the rule still fires.

Example target structure:

```text
src/bot050/context/ApiContext.tsx       # provider/component only
src/bot050/context/apiContextValue.ts   # context object and hook/helper exports
```

- [ ] Split one file at a time.
- [ ] After each split, run a focused eslint command on the original `.tsx` and new `.ts`.
- [ ] After the batch, run:

```bash
cd "<repo-root>/web"
npm run typecheck
npm test -- --run src/bot050 src/lib src/components/ui
```

Expected result: all `react-refresh/only-export-components` errors are gone without changing provider behavior.

### Phase 3: Test Probe Hook Purity

**Likely files:**
- `web/src/bot050/sidebar-right/__tests__/PropertyEditor.test.tsx`
- `web/src/bot050/sidebar-right/__tests__/RevisionsTimeline.test.tsx`

Pattern to remove:

```tsx
let store: ReturnType<typeof usePolicyGraphStore> | null = null;
function Capture() {
  store = usePolicyGraphStore();
  return null;
}
```

Use a callback prop or effect capture instead:

```tsx
function Capture({ onStore }: { onStore: (store: ReturnType<typeof usePolicyGraphStore>) => void }) {
  const store = usePolicyGraphStore();
  useEffect(() => {
    onStore(store);
  }, [onStore, store]);
  return null;
}
```

- [ ] Apply the capture pattern to each failing test.
- [ ] Run:

```bash
cd "<repo-root>/web"
npm test -- --run src/bot050/sidebar-right/__tests__/PropertyEditor.test.tsx src/bot050/sidebar-right/__tests__/RevisionsTimeline.test.tsx
npx eslint src/bot050/sidebar-right/__tests__/PropertyEditor.test.tsx src/bot050/sidebar-right/__tests__/RevisionsTimeline.test.tsx
```

Expected result: tests pass and `react-hooks/globals` is gone.

### Phase 4: Hooks State Reset And Dependency Fixes

**Likely files:**
- `web/src/bot050/canvas/useSigmaGraphInteractions.ts`
- `web/src/bot050/chat/ChatPanel.tsx`
- `web/src/bot050/citations/viewers/TextViewer.tsx`
- `web/src/bot050/sidebar-right/PropertyEditor.tsx`
- `web/src/bot100/components/SessionSidebar.tsx`
- `web/src/components/AbsoluteTimelineWidget.tsx`
- `web/src/components/ChinaProvinceMapWidget.tsx`
- `web/src/components/CountryWidgetGeneric.tsx`
- `web/src/components/CountryWidget_CN.tsx`
- `web/src/components/CountryWidget_UK.tsx`
- `web/src/components/PremiumRatioWidget.tsx`
- `web/src/components/classcompare/ClassCompareModule.tsx`
- `web/src/components/comparator/PricingTable.tsx`
- `web/src/components/CountryWidgets.tsx`
- `web/src/components/DataPivotExplorer.tsx`
- `web/src/components/explorer/ExplorerModule.tsx`
- `web/src/lib/ComparatorContext.tsx`

Rules:
- Do not blindly add dependency arrays if it causes refetch loops.
- Prefer event-handler resets where the reset is triggered by user input.
- Prefer derived empty data during render when no `drugId` / no selection is present.
- For async fetch effects, keep cancellation guards and avoid state writes after unmount.
- For callback refs in Sigma code, move `ref.current = ...` into `useEffect` or use a stable callback wrapper.

Concrete approach by pattern:

1. **Guard branch reset pattern**

Before:

```tsx
useEffect(() => {
  if (!drugId) { setData([]); return; }
  // fetch...
}, [drugId]);
```

After options:
- If empty UI can be derived, use `const visibleData = drugId ? data : []`.
- If the state must be cleared, clear it when the user clears the input/selection.
- If neither works, use keyed component remount from the parent only when behavior is clearly equivalent.

2. **Effect-triggered close/open pattern**

Before:

```tsx
useEffect(() => {
  if (settled && !prevSettled.current) setOpen(false);
  prevSettled.current = settled;
}, [settled]);
```

After:
- Move the close action to the event that marks the turn settled if locally controlled.
- Or use a keyed/remount boundary if the UI is purely transient.
- If a direct effect is the only safe expression, document why and consider a narrow inline rule disable only for that line, not global config.

3. **Fetch function dependency warnings**

Before:

```tsx
useEffect(() => {
  if (activeTab === "browse") fetchBrowse();
}, [fetchBrowse, activeTab]);
```

After:
- Ensure `fetchBrowse` is `useCallback` with complete dependencies.
- Or inline the fetch logic inside the effect and depend on primitive query keys.

- [ ] Work one file at a time.
- [ ] For each behavior-sensitive file, run its focused tests if present.
- [ ] After the batch, run:

```bash
cd "<repo-root>/web"
npm run typecheck
npx eslint .
```

Expected result: no hook-rule errors, no dependency warnings.

### Phase 5: Full Verification

- [ ] Run the full completion criteria commands exactly as listed.
- [ ] If `npm run lint` passes but warnings remain, run `npx eslint . --max-warnings=0` and continue until it passes.
- [ ] Run `mcp__gitnexus__.detect_changes(repo="BOT003", scope="all")`.
- [ ] Summarize the final blast radius honestly. A high/critical GitNexus label is plausible because this repo has broad UI flows; do not hide it.
- [ ] Final response should include:
  - exact commands run,
  - pass/fail result,
  - changed categories,
  - residual risks.

---

## Next Conversation Prompt

Copy this into a new Codex conversation:

```text
继续在 <repo-root> 工作。

请直接执行 docs/specs/2026-05-16-bot003-full-lint-debt-handoff-plan.md 里的计划，目标是清完 BOT003 web 全仓 lint 债，同时维持现有功能不变。

关键要求：
- 不要重置或回滚已有 dirty worktree；先读 git status 和计划文件。
- 遵守 BOT003/AGENTS.md：修改函数/类/方法前跑 GitNexus impact，结束前跑 detect_changes。
- 把这次工作当作独立 lint-debt slice，不做 UI/架构重设计。
- 按计划先机械低风险项，再 fast-refresh 拆文件，再处理 hooks 规则。
- 完成标准是这些命令全部通过：
  cd "<repo-root>/web"
  npm run lint
  npx eslint . --max-warnings=0
  npm run typecheck
  npm test -- --run
  npm run build
  cd "<repo-root>"
  .venv/bin/python -m pytest tests -q
  git diff --check

最后请给我：变更摘要、验证结果、GitNexus detect_changes 风险说明、是否还有残留 lint/测试风险。
```
