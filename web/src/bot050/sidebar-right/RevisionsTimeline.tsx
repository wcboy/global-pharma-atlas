/**
 * RevisionsTimeline — unified commit-style timeline (Phase 1).
 *
 * Replaces the flat per-revision list with one entry per commit batch:
 * an agent commit_drafts call collapses to a single row showing
 * "助手 · 12 项变动 · 2 分钟前", clickable to expand all bundled
 * revisions with their before/after diffs. Manual single-row edits
 * arrive as 'synthetic_orphan' commits — exactly one revision wrapped
 * to fit the same shape, so the renderer doesn't fork on source.
 *
 * Backed by `GET /api/commits?scene_id=...`. The right-sidebar still
 * collapses by default (CollapsibleSection) — users opt in.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bot,
  ChevronDown,
  ChevronRight,
  History,
  RefreshCw,
  User,
} from "lucide-react";
import { useStore } from "zustand";
import { useApiClient } from "../context/apiContextValue";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import type { components } from "../types/api";
import { parseBackendIso } from "../utils/datetime";

type CommitRead = components["schemas"]["CommitRead"];
type RevisionRead = components["schemas"]["RevisionRead"];

const TABLE_LABELS: Record<string, string> = {
  entities: "节点",
  relations: "关系",
  groups: "分组",
  issues: "议题",
  solutions: "方案",
};

const OP_STYLES: Record<string, { label: string; cls: string }> = {
  insert: {
    label: "新增",
    cls: "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-200",
  },
  update: {
    label: "修改",
    cls: "bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-200",
  },
  commit_replace: {
    label: "提交修改",
    cls: "bg-indigo-100 text-indigo-700 dark:bg-indigo-900/40 dark:text-indigo-200",
  },
  soft_delete: {
    label: "删除",
    cls: "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-200",
  },
};

function formatBeijingTime(iso: string): string {
  // User asked for absolute Beijing-TZ stamps instead of "X 前" relative.
  // Pin to Asia/Shanghai so the display is identical regardless of the
  // browser's local TZ (the project is Beijing-based; relative times
  // were drifting under timezone skew anyway).
  const date = parseBackendIso(iso);
  return date.toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function formatActor(actor: string): string {
  if (actor === "user") return "你";
  if (actor.startsWith("agent:")) return "图谱助手";
  if (actor === "system") return "系统";
  return actor;
}

function summarizeRow(rev: RevisionRead): string {
  const after = rev.after_json;
  const before = rev.before_json;
  const data = after ?? before;
  if (!data) return rev.row_id.slice(0, 8);
  const label = (data["label"] ?? data["name"]) as string | undefined;
  return label ?? rev.row_id.slice(0, 8);
}

function commitHeadline(commit: CommitRead): string {
  // Single-revision commits (synthetic_orphan + Phase-2A manual_edit
  // wrappers) show the row's label so the user can read what changed
  // at a glance — "节点 · 商保支付主体".
  if (commit.revisions.length === 1) {
    const rev = commit.revisions[0];
    const tableLabel = TABLE_LABELS[rev.table_name] ?? rev.table_name;
    return `${tableLabel} · ${summarizeRow(rev)}`;
  }
  // Multi-revision commits (agent batches, system_restore): aggregate
  // by table for a one-glance summary — "节点 ×3 · 关系 ×2".
  const byTable = new Map<string, number>();
  for (const r of commit.revisions) {
    byTable.set(r.table_name, (byTable.get(r.table_name) ?? 0) + 1);
  }
  const fragments = Array.from(byTable.entries()).map(
    ([t, n]) => `${TABLE_LABELS[t] ?? t} ×${n}`,
  );
  return fragments.join(" · ");
}

export function RevisionsTimeline() {
  const store = usePolicyGraphStore();
  const apiClient = useApiClient();
  const activeSceneId = useStore(store, (state) => state.activeSceneId);
  const revisionsTick = useStore(store, (state) => state.revisionsTick);
  const [items, setItems] = useState<CommitRead[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [restoreTarget, setRestoreTarget] = useState<CommitRead | null>(null);
  const [restoreInFlight, setRestoreInFlight] = useState(false);
  const [restoreError, setRestoreError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!activeSceneId) {
      setItems([]);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const rows = await apiClient.listSceneCommits(activeSceneId, 50);
      setItems(rows);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "拉取失败");
    } finally {
      setLoading(false);
    }
  }, [activeSceneId, apiClient]);

  useEffect(() => {
    void refresh();
  }, [refresh, revisionsTick]);

  // Pre-compute "what falls under each rollback" so the confirm modal can
  // tell the user "将撤销此后 X 次提交、Y 条变动" without an extra round
  // trip. items is newest-first, so everything BEFORE the target's index
  // is what would be reverted (excluding system_restore commits, which
  // the backend filter already skips, and excluding the target itself).
  const rollbackImpact = useMemo(() => {
    if (!restoreTarget) return { commits: 0, revisions: 0 };
    const idx = items.findIndex((c) => c.id === restoreTarget.id);
    if (idx <= 0) return { commits: 0, revisions: 0 };
    let commits = 0;
    let revisions = 0;
    for (let i = 0; i < idx; i += 1) {
      const c = items[i];
      if (c.source === "system_restore") continue;
      commits += 1;
      revisions += c.revision_count;
    }
    return { commits, revisions };
  }, [items, restoreTarget]);

  const handleConfirmRestore = useCallback(async () => {
    if (!restoreTarget || !activeSceneId) return;
    setRestoreInFlight(true);
    setRestoreError(null);
    try {
      await apiClient.restoreCommit(restoreTarget.id);
      setRestoreTarget(null);
      // Pull the scene's graph back into sync with the rolled-back state,
      // then refresh the commit timeline so the new system_restore row
      // shows up at the top.
      await store.getState().loadSceneGraph(activeSceneId);
      store.getState().bumpRevisions();
    } catch (cause) {
      setRestoreError(
        cause instanceof Error ? cause.message : "回滚失败",
      );
    } finally {
      setRestoreInFlight(false);
    }
  }, [activeSceneId, apiClient, restoreTarget, store]);

  if (!activeSceneId) {
    return <p className="text-xs opacity-50">未选择场景。</p>;
  }

  return (
    <div className="flex flex-col gap-2 text-sm">
      <div className="flex items-center justify-between text-[11px] opacity-60">
        <span>{items.length === 0 ? "暂无提交" : `${items.length} 条提交`}</span>
        <button
          type="button"
          aria-label="刷新提交历史"
          onClick={() => void refresh()}
          disabled={loading}
          className="rounded-md border border-black/5 p-1 hover:bg-slate-50 disabled:opacity-40 dark:border-white/5 dark:hover:bg-slate-900"
        >
          <RefreshCw
            className={`h-3 w-3 ${loading ? "animate-spin" : ""}`}
            aria-hidden
          />
        </button>
      </div>
      {error ? <p className="text-xs text-red-600">{error}</p> : null}
      {items.length > 0 ? (
        // Cap the visible block at ~7 rows; overflow scrolls inside this
        // box so the right sidebar (and the page layout) never grow tall
        // enough to push the canvas / left toolbar out of place when the
        // user expands a long history.
        <ul className="flex max-h-[280px] flex-col gap-1 overflow-y-auto pr-1">
          {items.map((commit, idx) => {
            const expanded = expandedId === commit.id;
            const isAgent = commit.actor.startsWith("agent:");
            const isOrphan = commit.source === "synthetic_orphan";
            const isSystemRestore = commit.source === "system_restore";
            // Newest commit (idx 0) has nothing to revert AFTER it.
            // synthetic_orphan rows wrap pre-Phase-2A revisions whose
            // commit_id is NULL — there's no real commit row in the DB
            // to target, so the rollback endpoint would 404.
            // system_restore commits are excluded as targets too —
            // pick the underlying commit instead.
            const canRestore = idx > 0 && !isSystemRestore && !isOrphan;
            return (
              <li
                key={commit.id}
                className="rounded-md border border-black/5 px-2 py-1.5 text-xs dark:border-white/5"
              >
                <div className="flex items-start gap-1">
                  <button
                    type="button"
                    onClick={() => setExpandedId(expanded ? null : commit.id)}
                    className="flex flex-1 items-start gap-2 text-left"
                    aria-expanded={expanded}
                  >
                    {expanded ? (
                      <ChevronDown
                        className="mt-0.5 h-3 w-3 shrink-0 opacity-60"
                        aria-hidden
                      />
                    ) : (
                      <ChevronRight
                        className="mt-0.5 h-3 w-3 shrink-0 opacity-60"
                        aria-hidden
                      />
                    )}
                    <span
                      className={`mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded ${
                        isSystemRestore
                          ? "bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-200"
                          : isAgent
                            ? "bg-violet-100 text-violet-700 dark:bg-violet-900/40 dark:text-violet-200"
                            : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                      }`}
                      aria-hidden
                    >
                      {isSystemRestore ? (
                        <History className="h-2.5 w-2.5" />
                      ) : isAgent ? (
                        <Bot className="h-2.5 w-2.5" />
                      ) : (
                        <User className="h-2.5 w-2.5" />
                      )}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-medium">
                        {commitHeadline(commit)}
                        {!isOrphan ? (
                          <span className="ml-1 text-[10px] font-normal opacity-60">
                            · {commit.revision_count} 项
                          </span>
                        ) : null}
                      </div>
                      <div className="text-[10px] opacity-60">
                        {formatActor(commit.actor)} ·{" "}
                        {formatBeijingTime(commit.recorded_at)}
                      </div>
                    </div>
                  </button>
                  {canRestore ? (
                    <button
                      type="button"
                      title="回到此版本（撤销此后的所有变动）"
                      aria-label={`回到此版本：${commitHeadline(commit)}`}
                      onClick={(event) => {
                        event.stopPropagation();
                        setRestoreTarget(commit);
                        setRestoreError(null);
                      }}
                      className="ml-1 mt-0.5 shrink-0 rounded p-1 text-amber-600 opacity-0 transition hover:bg-amber-50 group-hover:opacity-100 focus-visible:opacity-100 dark:text-amber-300 dark:hover:bg-amber-950/40 [li:hover_&]:opacity-100"
                    >
                      <History className="h-3 w-3" aria-hidden />
                    </button>
                  ) : null}
                </div>
                {expanded ? (
                  <ul className="mt-2 flex flex-col gap-1.5 border-l border-slate-200 pl-2 dark:border-slate-700">
                    {commit.revisions.map((rev) => {
                      const op = OP_STYLES[rev.op] ?? {
                        label: rev.op,
                        cls:
                          "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300",
                      };
                      const tableLabel =
                        TABLE_LABELS[rev.table_name] ?? rev.table_name;
                      return (
                        <li key={rev.id} className="text-[11px]">
                          <div className="flex items-baseline gap-2">
                            <span
                              className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-medium ${op.cls}`}
                            >
                              {op.label}
                            </span>
                            <span className="truncate">
                              {tableLabel} · {summarizeRow(rev)}
                            </span>
                          </div>
                          <div className="mt-1 grid gap-1.5">
                            <DiffBlock label="变更前" value={rev.before_json} />
                            <DiffBlock label="变更后" value={rev.after_json} />
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
      {restoreTarget ? (
        <RestoreConfirmModal
          target={restoreTarget}
          impact={rollbackImpact}
          inFlight={restoreInFlight}
          error={restoreError}
          onCancel={() => {
            if (restoreInFlight) return;
            setRestoreTarget(null);
            setRestoreError(null);
          }}
          onConfirm={() => void handleConfirmRestore()}
        />
      ) : null}
    </div>
  );
}


function RestoreConfirmModal({
  target,
  impact,
  inFlight,
  error,
  onCancel,
  onConfirm,
}: {
  target: CommitRead;
  impact: { commits: number; revisions: number };
  inFlight: boolean;
  error: string | null;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="restore-modal-title"
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/40 backdrop-blur-sm"
      onClick={(event) => {
        // Click on backdrop closes the modal.
        if (event.target === event.currentTarget) onCancel();
      }}
    >
      <div className="w-[min(420px,90vw)] rounded-lg border border-black/10 bg-white p-4 shadow-xl dark:border-white/10 dark:bg-slate-900">
        <h2
          id="restore-modal-title"
          className="text-sm font-semibold"
        >
          回到此版本？
        </h2>
        <p className="mt-2 text-xs leading-relaxed opacity-80">
          目标版本：<span className="font-medium">{commitHeadline(target)}</span>
          {" · "}
          {formatActor(target.actor)} · {formatBeijingTime(target.recorded_at)}
        </p>
        <p className="mt-3 text-xs leading-relaxed">
          {impact.commits === 0 ? (
            <span className="opacity-70">
              此后没有需要撤销的变动，回滚仅会写入一条系统提交作为标记。
            </span>
          ) : (
            <>
              将撤销此后{" "}
              <span className="font-semibold text-amber-700 dark:text-amber-300">
                {impact.commits} 次提交
              </span>
              、
              <span className="font-semibold text-amber-700 dark:text-amber-300">
                {impact.revisions} 条变动
              </span>
              。回滚本身会写入一条新的系统提交，可再次回滚向前。
            </>
          )}
        </p>
        <p className="mt-2 text-[11px] opacity-60">
          注：实体跨场景共享，仅当前场景的变动会被撤销；议题/方案不在回滚范围内。
        </p>
        {error ? (
          <p className="mt-2 rounded bg-red-50 p-2 text-xs text-red-700 dark:bg-red-950/40 dark:text-red-200">
            {error}
          </p>
        ) : null}
        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={inFlight}
            className="rounded-md border border-black/10 px-3 py-1.5 text-xs hover:bg-slate-50 disabled:opacity-40 dark:border-white/10 dark:hover:bg-slate-800"
          >
            取消
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={inFlight}
            className="rounded-md bg-amber-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {inFlight ? "回滚中…" : "确认回滚"}
          </button>
        </div>
      </div>
    </div>
  );
}

function DiffBlock({
  label,
  value,
}: {
  label: string;
  value: Record<string, unknown> | null | undefined;
}) {
  return (
    <div className="rounded border border-black/5 bg-slate-50 p-2 dark:border-white/5 dark:bg-slate-900/40">
      <div className="mb-1 text-[10px] font-semibold uppercase opacity-60">
        {label}
      </div>
      {value ? (
        <pre className="overflow-x-auto whitespace-pre-wrap break-words text-[10px] leading-relaxed">
          {JSON.stringify(value, null, 2)}
        </pre>
      ) : (
        <span className="text-[10px] italic opacity-50">空</span>
      )}
    </div>
  );
}
