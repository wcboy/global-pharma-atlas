import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type FormEvent,
  type PointerEvent as ReactPointerEvent,
} from "react";
import { AlertTriangle, ChevronDown, ChevronUp, Download, GripHorizontal, Maximize2, Plus, Trash2 } from "lucide-react";
import { useStore } from "zustand";
import { SEVERITY_VISUAL, STATUS_LABEL, severityVisualFor } from "../canvas/issueVisuals";
import { CitationButton } from "../citations";
import { useDeleteConfirm } from "../components/deleteConfirmContext";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import type { Severity } from "../store";
import { IssueExportModal } from "./IssueExportModal";
import { buildPolicyToolIssueSections } from "./policyToolIssues";

const SEVERITY_OPTIONS: Severity[] = ["critical", "high", "medium", "low"];
const FRAME_STORAGE_KEY = "bot050:issues-panel:frame";
const FRAME_MARGIN = 16;
const MIN_WIDTH = 420;
const MIN_HEIGHT = 360;

type IssuesPanelFrame = {
  x: number;
  y: number;
  width: number;
  height: number;
};

type IssuesPanelBounds = {
  width: number;
  height: number;
};

type IssuesPanelInteraction = {
  mode: "drag" | "resize";
  corner?: IssuesPanelResizeCorner;
  pointerId: number;
  startClientX: number;
  startClientY: number;
  startFrame: IssuesPanelFrame;
  bounds: IssuesPanelBounds;
};

type IssuesPanelResizeCorner = "nw" | "ne" | "sw" | "se";

const RESIZE_HANDLES: Array<{
  corner: IssuesPanelResizeCorner;
  ariaLabel: string;
  className: string;
  iconClassName: string;
}> = [
  {
    corner: "nw",
    ariaLabel: "从左上角调整问题面板大小",
    className: "left-1 top-1 cursor-nwse-resize",
    iconClassName: "rotate-180",
  },
  {
    corner: "ne",
    ariaLabel: "从右上角调整问题面板大小",
    className: "right-1 top-1 cursor-nesw-resize",
    iconClassName: "-rotate-90",
  },
  {
    corner: "sw",
    ariaLabel: "从左下角调整问题面板大小",
    className: "bottom-1 left-1 cursor-nesw-resize",
    iconClassName: "rotate-90",
  },
  {
    corner: "se",
    ariaLabel: "从右下角调整问题面板大小",
    className: "bottom-1 right-1 cursor-nwse-resize",
    iconClassName: "",
  },
];

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

function getPanelBounds(panel: HTMLElement | null): IssuesPanelBounds {
  const layout = panel?.closest<HTMLElement>(".bot050-layout");
  const rect = layout?.getBoundingClientRect();
  const width = rect && rect.width > 0 ? rect.width : window.innerWidth;
  const height = rect && rect.height > 0 ? rect.height : window.innerHeight;
  return {
    width: Math.max(width || 1024, MIN_WIDTH + FRAME_MARGIN * 2),
    height: Math.max(height || 768, MIN_HEIGHT + FRAME_MARGIN * 2),
  };
}

function normalizeFrame(frame: IssuesPanelFrame, bounds: IssuesPanelBounds): IssuesPanelFrame {
  const availableWidth = Math.max(260, bounds.width - FRAME_MARGIN * 2);
  const availableHeight = Math.max(240, bounds.height - FRAME_MARGIN * 2);
  const minWidth = Math.min(MIN_WIDTH, availableWidth);
  const minHeight = Math.min(MIN_HEIGHT, availableHeight);
  const width = clamp(frame.width, minWidth, availableWidth);
  const height = clamp(frame.height, minHeight, availableHeight);
  const maxX = Math.max(FRAME_MARGIN, bounds.width - width - FRAME_MARGIN);
  const maxY = Math.max(FRAME_MARGIN, bounds.height - height - FRAME_MARGIN);
  return {
    x: Math.round(clamp(frame.x, FRAME_MARGIN, maxX)),
    y: Math.round(clamp(frame.y, FRAME_MARGIN, maxY)),
    width: Math.round(width),
    height: Math.round(height),
  };
}

function defaultFrame(bounds: IssuesPanelBounds): IssuesPanelFrame {
  const width = Math.min(
    bounds.width - FRAME_MARGIN * 2,
    Math.max(MIN_WIDTH, Math.floor(bounds.width / 2) - FRAME_MARGIN),
  );
  const height = Math.min(
    bounds.height - FRAME_MARGIN * 2,
    Math.max(MIN_HEIGHT, bounds.height - 96),
  );
  return normalizeFrame(
    {
      x: FRAME_MARGIN,
      y: FRAME_MARGIN,
      width,
      height,
    },
    bounds,
  );
}

function readStoredFrame(): IssuesPanelFrame | null {
  try {
    const raw = window.localStorage.getItem(FRAME_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<IssuesPanelFrame>;
    if (
      typeof parsed.x !== "number" ||
      typeof parsed.y !== "number" ||
      typeof parsed.width !== "number" ||
      typeof parsed.height !== "number" ||
      !Number.isFinite(parsed.x) ||
      !Number.isFinite(parsed.y) ||
      !Number.isFinite(parsed.width) ||
      !Number.isFinite(parsed.height)
    ) {
      return null;
    }
    return {
      x: parsed.x,
      y: parsed.y,
      width: parsed.width,
      height: parsed.height,
    };
  } catch {
    return null;
  }
}

function writeStoredFrame(frame: IssuesPanelFrame): void {
  try {
    window.localStorage.setItem(FRAME_STORAGE_KEY, JSON.stringify(frame));
  } catch {
    // localStorage may be disabled in embedded/private contexts.
  }
}

function resizeFrameFromCorner(
  frame: IssuesPanelFrame,
  bounds: IssuesPanelBounds,
  corner: IssuesPanelResizeCorner,
  deltaX: number,
  deltaY: number,
): IssuesPanelFrame {
  const availableWidth = Math.max(260, bounds.width - FRAME_MARGIN * 2);
  const availableHeight = Math.max(240, bounds.height - FRAME_MARGIN * 2);
  const minWidth = Math.min(MIN_WIDTH, availableWidth);
  const minHeight = Math.min(MIN_HEIGHT, availableHeight);
  let x = frame.x;
  let y = frame.y;
  let width = frame.width;
  let height = frame.height;

  if (corner.includes("w")) {
    const right = frame.x + frame.width;
    x = clamp(frame.x + deltaX, FRAME_MARGIN, right - minWidth);
    width = right - x;
  } else {
    const maxRight = bounds.width - FRAME_MARGIN;
    const right = clamp(frame.x + frame.width + deltaX, frame.x + minWidth, maxRight);
    width = right - frame.x;
  }

  if (corner.includes("n")) {
    const bottom = frame.y + frame.height;
    y = clamp(frame.y + deltaY, FRAME_MARGIN, bottom - minHeight);
    height = bottom - y;
  } else {
    const maxBottom = bounds.height - FRAME_MARGIN;
    const bottom = clamp(frame.y + frame.height + deltaY, frame.y + minHeight, maxBottom);
    height = bottom - frame.y;
  }

  return normalizeFrame({ x, y, width, height }, bounds);
}

export function IssuesPanel() {
  const store = usePolicyGraphStore();
  const { requestDeleteConfirm } = useDeleteConfirm();
  const issues = useStore(store, (state) => state.issues);
  const entities = useStore(store, (state) => state.entities);
  const relations = useStore(store, (state) => state.relations);
  const activeSceneId = useStore(store, (state) => state.activeSceneId);
  const selection = useStore(store, (state) => state.selection);
  const documents = useStore(store, (state) => state.documents);
  const [collapsed, setCollapsed] = useState(true);
  const [adding, setAdding] = useState(false);
  const [newLabel, setNewLabel] = useState("");
  const [newSeverity, setNewSeverity] = useState<Severity>("medium");
  const [exporting, setExporting] = useState(false);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const interactionRef = useRef<IssuesPanelInteraction | null>(null);
  const [frame, setFrame] = useState<IssuesPanelFrame | null>(() => readStoredFrame());

  const list = Array.from(issues.values());
  // already sorted by backend by severity ASC then created_at, but
  // optimistic in-memory updates may add to the end — re-sort defensively.
  list.sort((a, b) => {
    const rank: Record<Severity, number> = { critical: 0, high: 1, medium: 2, low: 3 };
    const sevDiff = rank[a.severity] - rank[b.severity];
    if (sevDiff !== 0) return sevDiff;
    return a.created_at.localeCompare(b.created_at);
  });

  const counts = {
    critical: list.filter((i) => i.severity === "critical").length,
    high: list.filter((i) => i.severity === "high").length,
    medium: list.filter((i) => i.severity === "medium").length,
    low: list.filter((i) => i.severity === "low").length,
  };
  const sections = buildPolicyToolIssueSections({ entities, relations, issues: list });

  useLayoutEffect(() => {
    if (collapsed) return;
    setFrame((current) => {
      const bounds = getPanelBounds(panelRef.current);
      return normalizeFrame(current ?? readStoredFrame() ?? defaultFrame(bounds), bounds);
    });
  }, [collapsed]);

  useEffect(() => {
    if (collapsed) return;
    function onResize() {
      setFrame((current) => {
        const bounds = getPanelBounds(panelRef.current);
        return normalizeFrame(current ?? defaultFrame(bounds), bounds);
      });
    }
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [collapsed]);

  useEffect(() => {
    if (collapsed || !frame) return;
    writeStoredFrame(frame);
  }, [collapsed, frame]);

  useEffect(() => {
    function onPointerMove(event: PointerEvent) {
      const interaction = interactionRef.current;
      if (!interaction || event.pointerId !== interaction.pointerId) return;
      event.preventDefault();
      event.stopPropagation();
      const deltaX = event.clientX - interaction.startClientX;
      const deltaY = event.clientY - interaction.startClientY;
      const nextFrame =
        interaction.mode === "drag"
          ? normalizeFrame(
              {
                ...interaction.startFrame,
                x: interaction.startFrame.x + deltaX,
                y: interaction.startFrame.y + deltaY,
              },
              interaction.bounds,
            )
          : resizeFrameFromCorner(
              interaction.startFrame,
              interaction.bounds,
              interaction.corner ?? "se",
              deltaX,
              deltaY,
            );
      setFrame(nextFrame);
    }

    function onPointerUp(event: PointerEvent) {
      const interaction = interactionRef.current;
      if (!interaction || event.pointerId !== interaction.pointerId) return;
      event.preventDefault();
      event.stopPropagation();
      interactionRef.current = null;
    }

    window.addEventListener("pointermove", onPointerMove, true);
    window.addEventListener("pointerup", onPointerUp, true);
    window.addEventListener("pointercancel", onPointerUp, true);
    return () => {
      window.removeEventListener("pointermove", onPointerMove, true);
      window.removeEventListener("pointerup", onPointerUp, true);
      window.removeEventListener("pointercancel", onPointerUp, true);
    };
  }, []);

  const beginInteraction = useCallback(
    (
      mode: IssuesPanelInteraction["mode"],
      event: ReactPointerEvent<HTMLElement>,
      corner?: IssuesPanelResizeCorner,
    ) => {
      if (event.button !== 0) return;
      event.preventDefault();
      event.stopPropagation();
      const bounds = getPanelBounds(panelRef.current);
      const startFrame = normalizeFrame(frame ?? defaultFrame(bounds), bounds);
      interactionRef.current = {
        mode,
        corner,
        pointerId: event.pointerId,
        startClientX: event.clientX,
        startClientY: event.clientY,
        startFrame,
        bounds,
      };
      setFrame(startFrame);
      event.currentTarget.setPointerCapture?.(event.pointerId);
    },
    [frame],
  );

  async function handleAdd(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!activeSceneId || !newLabel.trim()) return;
    try {
      const created = await store.getState().createIssue({
        scene_id: activeSceneId,
        label: newLabel.trim(),
        severity: newSeverity,
        status: "open",
        anchored_entity_ids: [],
        anchored_relation_ids: [],
        source_doc_ids: [],
        source_refs: [],
        created_via: "manual",
        attributes: {},
        tags: [],
        extra: {},
      });
      setNewLabel("");
      setNewSeverity("medium");
      setAdding(false);
      store.getState().setSelection({ type: "issue", id: created.id });
    } catch (err) {
      window.alert(`新建失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleDelete(issueId: string, label: string) {
    const ok = await requestDeleteConfirm({
      title: "删除问题？",
      body: `将删除「${label}」。`,
    });
    if (!ok) return;
    try {
      await store.getState().deleteIssue(issueId);
    } catch (err) {
      window.alert(`删除失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  if (collapsed) {
    return (
      <div className="absolute bottom-4 left-4 z-50">
        <button
          type="button"
          className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-white/95 px-3 py-1.5 text-xs font-medium text-amber-700 shadow-sm backdrop-blur hover:bg-amber-50 dark:border-amber-700 dark:bg-slate-950/95 dark:text-amber-300 dark:hover:bg-slate-900"
          onClick={() => setCollapsed(false)}
          title="查看本场景下的政策落地问题"
        >
          <AlertTriangle className="h-3.5 w-3.5" aria-hidden />
          问题面板 · {list.length}
          {counts.critical > 0 ? (
            <span className="ml-1 rounded-full bg-red-600 px-1.5 text-[10px] text-white">
              致命 {counts.critical}
            </span>
          ) : null}
          <ChevronUp className="h-3 w-3" aria-hidden />
        </button>
      </div>
    );
  }

  const fallbackFrame = defaultFrame(getPanelBounds(null));
  const activeFrame = frame ?? fallbackFrame;
  const panelStyle: CSSProperties = {
    left: activeFrame.x,
    top: activeFrame.y,
    width: activeFrame.width,
    height: activeFrame.height,
  };

  return (
    <div
      ref={panelRef}
      data-testid="issues-panel"
      className="absolute z-50 flex min-h-0 flex-col gap-2 overflow-hidden rounded-lg border border-amber-200 bg-white/95 p-3 pb-5 shadow-md backdrop-blur dark:border-amber-800 dark:bg-slate-950/95"
      style={panelStyle}
    >
      <div className="flex shrink-0 items-start justify-between gap-2">
        <div
          data-testid="issues-panel-drag-handle"
          className="-m-1 min-w-0 flex-1 cursor-move select-none rounded-md p-1 touch-none"
          title="拖动面板位置"
          onPointerDown={(event) => beginInteraction("drag", event)}
        >
          <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-700 dark:text-amber-300">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden />
            <span className="truncate">政策落地问题 · {list.length}</span>
            <GripHorizontal className="h-3.5 w-3.5 shrink-0 text-amber-300" aria-hidden />
          </div>
        </div>
        <button
          type="button"
          aria-label="收起"
          className="mr-3 rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
          onClick={() => setCollapsed(true)}
        >
          <ChevronDown className="h-4 w-4" aria-hidden />
        </button>
      </div>
      <div className="flex shrink-0 gap-1 text-[10px]">
        {SEVERITY_OPTIONS.map((s) => (
          <span
            key={s}
            className="rounded px-1.5 py-0.5 font-medium text-white"
            style={{ backgroundColor: SEVERITY_VISUAL[s].color, opacity: counts[s] > 0 ? 1 : 0.3 }}
          >
            {SEVERITY_VISUAL[s].label} {counts[s]}
          </span>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto pr-1">
        {sections.length === 0 ? (
          <p className="py-3 text-center text-xs text-slate-400">
            尚无问题。点击 "+ 新增" 或上传访谈稿让 GLM 抽取（M9.next）。
          </p>
        ) : (
          <div className="flex flex-col gap-2">
            {sections.map((section) => (
              <section key={section.id} className="rounded-md border border-amber-100 bg-amber-50/40 p-1.5 dark:border-amber-900/50 dark:bg-amber-950/20">
                <div className="mb-1 flex items-center justify-between gap-2 px-1 text-[11px] font-semibold text-amber-800 dark:text-amber-200">
                  <span className="truncate">{section.label}</span>
                  <span className="shrink-0 rounded bg-white/80 px-1.5 py-0.5 text-[10px] text-amber-700 dark:bg-slate-900/70 dark:text-amber-200">
                    {section.issues.length}
                  </span>
                </div>
                {section.issues.length === 0 ? (
                  <p className="px-1 py-1 text-[11px] text-slate-400">暂无匹配问题</p>
                ) : (
                  <ul className="flex flex-col gap-1">
                    {section.issues.map((issue) => {
                      const sv = severityVisualFor(issue.severity);
                      const isSelected = selection.type === "issue" && selection.id === issue.id;
                      const solutionCount = (issue.solutions ?? []).length;
                      return (
                        <li
                          key={`${section.id}-${issue.id}`}
                          className={[
                            "group flex items-start gap-2 rounded-md border bg-white/80 p-2 text-xs transition cursor-pointer dark:bg-slate-950/60",
                            isSelected
                              ? "border-sky-400 bg-sky-50 dark:bg-sky-950/40"
                              : "border-transparent hover:bg-slate-50 dark:hover:bg-slate-900",
                          ].join(" ")}
                          onClick={() => {
                            store.getState().setSelection({ type: "issue", id: issue.id });
                            store.getState().setPreviewIssueId(issue.id);
                          }}
                        >
                          <span
                            className="mt-0.5 inline-block h-2.5 w-2.5 shrink-0 rounded-full"
                            style={{ backgroundColor: sv.color }}
                            title={sv.label}
                          />
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-1.5">
                              <span className="truncate font-medium">{issue.label}</span>
                              {issue.citations && issue.citations.length > 0 ? (
                                <CitationButton
                                  citations={issue.citations}
                                  ariaLabelPrefix={`问题 ${issue.label}`}
                                />
                              ) : null}
                            </div>
                            <div className="mt-0.5 flex items-center gap-2 text-[10px] opacity-60">
                              <span>{STATUS_LABEL[issue.status]}</span>
                              <span>
                                锚定 {issue.anchored_entity_ids.length}/{issue.anchored_relation_ids.length}
                              </span>
                              {solutionCount > 0 ? <span>方案 {solutionCount}</span> : null}
                              {issue.source_doc_ids.length > 0 ? (
                                <span
                                  title={issue.source_doc_ids
                                    .map(
                                      (id) =>
                                        documents.find((d) => d.id === id)?.filename ??
                                        id.slice(0, 8),
                                    )
                                    .join("\n")}
                                >
                                  · 📄
                                  {issue.source_doc_ids
                                    .map(
                                      (id) =>
                                        documents.find((d) => d.id === id)?.filename?.slice(0, 12) ??
                                        id.slice(0, 6),
                                    )
                                    .join("·")}
                                </span>
                              ) : null}
                            </div>
                            {solutionCount > 0 ? (
                              <div className="mt-1 flex flex-col gap-0.5 text-[10px] leading-snug text-emerald-800 dark:text-emerald-200">
                                {(issue.solutions ?? []).slice(0, 2).map((solution) => (
                                  <div key={solution.id} className="truncate">
                                    {solution.label}
                                  </div>
                                ))}
                                {solutionCount > 2 ? (
                                  <div className="opacity-70">+{solutionCount - 2}</div>
                                ) : null}
                              </div>
                            ) : null}
                          </div>
                          <button
                            type="button"
                            aria-label="删除问题"
                            className="hidden text-slate-400 hover:text-red-600 group-hover:block"
                            onClick={(event) => {
                              event.stopPropagation();
                              void handleDelete(issue.id, issue.label);
                            }}
                          >
                            <Trash2 className="h-3.5 w-3.5" aria-hidden />
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </section>
            ))}
          </div>
        )}
      </div>
      {adding ? (
        <form onSubmit={handleAdd} className="flex shrink-0 flex-col gap-1.5 border-t border-slate-200 pt-2 dark:border-slate-700">
          <input
            autoFocus
            placeholder="问题简述（如：惠民保死亡螺旋）"
            className="rounded-md border border-black/10 bg-white px-2 py-1 text-xs dark:border-white/10 dark:bg-black/20"
            value={newLabel}
            onChange={(event) => setNewLabel(event.target.value)}
          />
          <div className="flex gap-1">
            <select
              className="flex-1 rounded-md border border-black/10 bg-white px-2 py-1 text-xs dark:border-white/10 dark:bg-black/20"
              value={newSeverity}
              onChange={(event) => setNewSeverity(event.target.value as Severity)}
            >
              {SEVERITY_OPTIONS.map((s) => (
                <option key={s} value={s}>
                  {SEVERITY_VISUAL[s].label} ({s})
                </option>
              ))}
            </select>
            <button
              type="submit"
              className="rounded-md bg-amber-600 px-2 py-1 text-xs text-white disabled:opacity-40"
              disabled={!activeSceneId || !newLabel.trim()}
            >
              新建
            </button>
            <button
              type="button"
              className="rounded-md border border-black/10 px-2 py-1 text-xs dark:border-white/10"
              onClick={() => {
                setAdding(false);
                setNewLabel("");
              }}
            >
              取消
            </button>
          </div>
        </form>
      ) : (
        <div className="flex shrink-0 gap-1">
          <button
            type="button"
            className="inline-flex flex-1 items-center justify-center gap-1 rounded-md border border-dashed border-amber-300 px-2 py-1 text-xs text-amber-700 hover:bg-amber-50 dark:border-amber-700 dark:text-amber-300 dark:hover:bg-amber-950/30"
            onClick={() => setAdding(true)}
            disabled={!activeSceneId}
          >
            <Plus className="h-3 w-3" aria-hidden />
            新增问题
          </button>
          <button
            type="button"
            className="inline-flex items-center justify-center gap-1 rounded-md border border-amber-300 px-2 py-1 text-xs text-amber-700 hover:bg-amber-50 disabled:opacity-40 dark:border-amber-700 dark:text-amber-300 dark:hover:bg-amber-950/30"
            onClick={() => setExporting(true)}
            disabled={!activeSceneId}
            title={list.length === 0 ? "导出 HTML 场景快照" : "导出 docx / pdf / csv / html"}
          >
            <Download className="h-3 w-3" aria-hidden />
            导出
          </button>
        </div>
      )}
      {exporting && activeSceneId ? (
        <IssueExportModal
          sceneId={activeSceneId}
          issues={list}
          onClose={() => setExporting(false)}
        />
      ) : null}
      {RESIZE_HANDLES.map((handle) => (
        <button
          key={handle.corner}
          type="button"
          data-testid={`issues-panel-resize-handle-${handle.corner}`}
          aria-label={handle.ariaLabel}
          title="拖动调整大小"
          className={[
            "absolute flex h-5 w-5 touch-none items-center justify-center rounded text-amber-300 hover:bg-amber-50 hover:text-amber-600 dark:hover:bg-slate-800",
            handle.className,
          ].join(" ")}
          onPointerDown={(event) => beginInteraction("resize", event, handle.corner)}
        >
          <Maximize2 className={["h-3 w-3", handle.iconClassName].join(" ")} aria-hidden />
        </button>
      ))}
    </div>
  );
}
