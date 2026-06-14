import { useMemo } from "react";
import { useStore } from "zustand";
import { useShallow } from "zustand/react/shallow";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { selectVisibleGroups } from "../store";

/**
 * iOS-style bottom “deck” of group (归属) names. Replaces dashed group
 * rectangles on the canvas. Selecting a chip sets `selection.type === "group"`
 * so {@link computeHighlightSets} highlights member nodes and internal
 * relations; click again to clear.
 */
export function GroupMembershipDeck() {
  const store = usePolicyGraphStore();
  const activeSceneId = useStore(store, (s) => s.activeSceneId);
  const selection = useStore(store, (s) => s.selection);
  const groups = useStore(store, useShallow(selectVisibleGroups));

  const sorted = useMemo(
    () => [...groups].sort((a, b) => a.label.localeCompare(b.label, "zh-Hans-CN")),
    [groups],
  );

  if (!activeSceneId || sorted.length === 0) return null;

  return (
    <div
      role="region"
      aria-label="归属组织"
      className="pointer-events-none absolute inset-x-0 bottom-3 z-40 flex justify-center px-3"
    >
      <div
        className={[
          "pointer-events-auto flex max-w-[min(96vw,720px)] items-center gap-2 rounded-2xl border border-black/10",
          "bg-white/78 px-3 py-2 shadow-lg backdrop-blur-xl dark:border-white/10 dark:bg-slate-950/78",
        ].join(" ")}
      >
        <span className="shrink-0 pl-1 text-[10px] font-semibold uppercase tracking-wide text-zinc-500 dark:text-zinc-400">
          归属
        </span>
        <div className="flex min-h-9 max-w-full gap-1.5 overflow-x-auto overscroll-x-contain py-0.5 [scrollbar-width:thin]">
          {sorted.map((g) => {
            const active = selection.type === "group" && selection.id === g.id;
            return (
              <button
                key={g.id}
                type="button"
                title={g.description ?? g.label}
                aria-pressed={active}
                onClick={() => {
                  if (active) {
                    store.getState().setSelection({ type: null, id: null });
                  } else {
                    store.getState().setSelection({ type: "group", id: g.id });
                  }
                }}
                className={[
                  "shrink-0 rounded-full border px-3 py-1.5 text-left text-xs font-medium transition",
                  active
                    ? "border-sky-500 bg-sky-500 text-white shadow-sm dark:border-sky-400 dark:bg-sky-600"
                    : "border-black/10 bg-white/90 text-slate-800 hover:bg-slate-50 dark:border-white/15 dark:bg-slate-900/90 dark:text-slate-100 dark:hover:bg-slate-800",
                ].join(" ")}
              >
                {g.label}
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
