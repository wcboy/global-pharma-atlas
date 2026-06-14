/**
 * Right-sidebar block: merged committed + draft (SSE) solutions for the
 * currently selected issue — visible without opening the floating preview.
 */

import { useMemo } from "react";
import { useStore } from "zustand";
import { CitationButton } from "../citations";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { mergeIssueSolutions } from "./issueSolutions";

export function IssueSolutionsPanel() {
  const store = usePolicyGraphStore();
  const selection = useStore(store, (s) => s.selection);
  const issue = useStore(store, (s) =>
    s.selection.type === "issue" && s.selection.id ? s.issues.get(s.selection.id) : undefined,
  );
  const draftById = useStore(store, (s) => s.draftSolutionById);
  const tombstoned = useStore(store, (s) => s.tombstonedSolutionIds);
  const replaced = useStore(store, (s) => s.replacedSolutionIds);
  const draftSolutionIds = useStore(store, (s) => s.draftSolutionIds);

  const rows = useMemo(() => {
    if (!issue) return [];
    return mergeIssueSolutions(issue, draftById, tombstoned, replaced);
  }, [issue, draftById, tombstoned, replaced]);

  if (selection.type !== "issue" || !selection.id) {
    return (
      <p className="text-xs leading-relaxed opacity-55">
        在左下角「政策落地问题」列表或画布中选中一个问题后，此处展示已入库方案及助手未提交的拟解决方案。
      </p>
    );
  }

  if (!issue) {
    return <p className="text-xs opacity-50">所选问题已不存在或尚未加载。</p>;
  }

  if (rows.length === 0) {
    return (
      <div className="text-xs leading-relaxed opacity-60">
        <p>当前问题尚无拟解决方案条目。</p>
        <p className="mt-1 opacity-80">
          若助手刚写入方案，请先查看对话侧沙箱计数；提交草稿后此处会显示已入库方案。
        </p>
      </div>
    );
  }

  return (
    <ul className="flex flex-col gap-2">
      {rows.map((sol) => {
        const isPendingDraft = draftSolutionIds.has(sol.id);
        const solCites = sol.citations ?? [];
        return (
          <li
            key={sol.id}
            className="rounded-md border border-emerald-200/80 bg-emerald-50/50 p-2 text-xs dark:border-emerald-900/50 dark:bg-emerald-950/30"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-1">
              <span className="font-semibold text-emerald-950 dark:text-emerald-100">{sol.label}</span>
              <span className="flex flex-wrap items-center gap-1">
                {isPendingDraft ? (
                  <span className="rounded bg-amber-200 px-1 py-0.5 text-[10px] font-medium text-amber-950 dark:bg-amber-900/60 dark:text-amber-100">
                    未提交
                  </span>
                ) : null}
                <span className="text-[10px] uppercase tracking-wide opacity-60">{sol.status ?? "proposed"}</span>
              </span>
            </div>
            {sol.description ? (
              <p className="mt-1 whitespace-pre-wrap leading-snug text-slate-800 dark:text-slate-200">
                {sol.description}
              </p>
            ) : null}
            {solCites.length > 0 ? (
              <div className="mt-1 flex justify-end">
                <CitationButton citations={solCites} ariaLabelPrefix={`方案 ${sol.label}`} />
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
