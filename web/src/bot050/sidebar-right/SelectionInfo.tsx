import { useMemo } from "react";
import { useStore } from "zustand";
import { SEVERITY_VISUAL, STATUS_LABEL } from "../canvas/issueVisuals";
import { CitationButton } from "../citations";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { mergeIssueSolutions } from "./issueSolutions";

export function SelectionInfo() {
  const store = usePolicyGraphStore();
  const selection = useStore(store, (state) => state.selection);
  const entity = useStore(store, (state) =>
    selection.type === "entity" && selection.id ? state.entities.get(selection.id) : undefined,
  );
  const relation = useStore(store, (state) =>
    selection.type === "relation" && selection.id ? state.relations.get(selection.id) : undefined,
  );
  const group = useStore(store, (state) =>
    selection.type === "group" && selection.id ? state.groups.get(selection.id) : undefined,
  );
  const issue = useStore(store, (state) =>
    selection.type === "issue" && selection.id ? state.issues.get(selection.id) : undefined,
  );
  const draftSolutionById = useStore(store, (state) => state.draftSolutionById);
  const tombstonedSolutionIds = useStore(store, (state) => state.tombstonedSolutionIds);
  const replacedSolutionIds = useStore(store, (state) => state.replacedSolutionIds);
  const draftSolutionIds = useStore(store, (state) => state.draftSolutionIds);

  const issueSolutions = useMemo(() => {
    if (!issue) return [];
    return mergeIssueSolutions(issue, draftSolutionById, tombstonedSolutionIds, replacedSolutionIds);
  }, [issue, draftSolutionById, tombstonedSolutionIds, replacedSolutionIds]);

  if (!selection.type || !selection.id) {
    return <p className="text-xs opacity-50">Select a graph item to inspect and edit it.</p>;
  }

  if (entity) {
    return (
      <div className="rounded-lg border border-black/10 p-3 text-sm dark:border-white/10">
        <div className="font-semibold">{entity.label}</div>
        <div className="mt-1 text-xs opacity-60">entity: {entity.actor_type}</div>
      </div>
    );
  }

  if (relation) {
    return (
      <div className="rounded-lg border border-black/10 p-3 text-sm dark:border-white/10">
        <div className="flex items-center gap-2">
          <span className="font-semibold">{relation.label}</span>
          {relation.citations && relation.citations.length > 0 ? (
            <CitationButton
              citations={relation.citations}
              ariaLabelPrefix={`关系 ${relation.label}`}
            />
          ) : null}
        </div>
        <div className="mt-1 text-xs opacity-60">relation: {relation.interaction_type}</div>
      </div>
    );
  }

  if (group) {
    return (
      <div className="rounded-lg border border-black/10 p-3 text-sm dark:border-white/10">
        <div className="font-semibold">{group.label}</div>
        <div className="mt-1 text-xs opacity-60">group: {group.semantic_type}</div>
      </div>
    );
  }

  if (issue) {
    const sv = SEVERITY_VISUAL[issue.severity];
    return (
      <div
        className="rounded-lg border p-3 text-sm dark:border-white/10"
        style={{ borderLeftColor: sv.color, borderLeftWidth: 4 }}
      >
        <div className="font-semibold">{issue.label}</div>
        <div className="mt-1 flex items-center gap-2 text-xs opacity-70">
          <span
            className="rounded px-1.5 py-0.5 font-medium text-white"
            style={{ backgroundColor: sv.color }}
          >
            {sv.label}
          </span>
          <span>{STATUS_LABEL[issue.status]}</span>
        </div>
        {issueSolutions.length > 0 ? (
          <div className="mt-2 border-t border-black/5 pt-2 dark:border-white/10">
            <div className="text-[10px] font-semibold uppercase tracking-wide opacity-50">
              拟解决方案 · {issueSolutions.length}
            </div>
            <ul className="mt-1 max-h-28 space-y-1 overflow-y-auto text-xs leading-snug">
              {issueSolutions.map((sol) => (
                <li key={sol.id} className="text-slate-800 dark:text-slate-200">
                  <span className="font-medium text-emerald-900 dark:text-emerald-200">{sol.label}</span>
                  {draftSolutionIds.has(sol.id) ? (
                    <span className="ml-1 rounded bg-amber-200/90 px-1 text-[9px] text-amber-950 dark:bg-amber-900/50 dark:text-amber-100">
                      未提交
                    </span>
                  ) : null}
                  {sol.description ? (
                    <span className="mt-0.5 block whitespace-pre-wrap opacity-85">{sol.description}</span>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    );
  }

  return <p className="text-xs opacity-50">Selected item is no longer available.</p>;
}
