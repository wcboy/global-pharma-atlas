/**
 * IssuePreview — read-focused summary popover for a policy-implementation
 * issue. Triggered from the IssuesPanel list; floats over the canvas just
 * to the right of the panel so the user can scan an issue's description,
 * source citations, and resolution notes without committing to the full
 * PropertyEditor edit form.
 *
 * Distinct from `selection`: opening the preview does not displace the
 * current canvas selection. The preview shows when `previewIssueId` is
 * set in the store and the corresponding issue is loaded.
 */

import {
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { GripHorizontal, Maximize2, X } from "lucide-react";
import { useStore } from "zustand";
import { SEVERITY_VISUAL, STATUS_LABEL } from "../canvas/issueVisuals";
import { CitationButton } from "../citations";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { mergeIssueSolutions } from "./issueSolutions";

type IssuePreviewFrame = {
  x: number;
  y: number;
  width: number;
  height: number;
};

type IssuePreviewBounds = {
  width: number;
  height: number;
};

type IssuePreviewInteraction = {
  mode: "drag" | "resize";
  pointerId: number;
  startClientX: number;
  startClientY: number;
  startFrame: IssuePreviewFrame;
  bounds: IssuePreviewBounds;
};

const FRAME_STORAGE_KEY = "bot050:issue-preview:frame";
const DEFAULT_WIDTH = 420;
const DEFAULT_HEIGHT = 520;
const MIN_WIDTH = 320;
const MIN_HEIGHT = 280;
const FRAME_MARGIN = 12;

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

function getPreviewBounds(panel: HTMLElement | null): IssuePreviewBounds {
  const parentRect = panel?.parentElement?.getBoundingClientRect();
  const parentWidth = parentRect && parentRect.width > 0 ? parentRect.width : window.innerWidth;
  const parentHeight =
    parentRect && parentRect.height > 0 ? parentRect.height : window.innerHeight;
  return {
    width: Math.max(parentWidth || 1024, MIN_WIDTH + FRAME_MARGIN * 2),
    height: Math.max(parentHeight || 768, MIN_HEIGHT + FRAME_MARGIN * 2),
  };
}

function defaultFrame(bounds: IssuePreviewBounds): IssuePreviewFrame {
  const width = Math.min(DEFAULT_WIDTH, Math.max(MIN_WIDTH, bounds.width - FRAME_MARGIN * 2));
  const height = Math.min(DEFAULT_HEIGHT, Math.max(MIN_HEIGHT, bounds.height - FRAME_MARGIN * 2));
  return normalizeFrame(
    {
      x: 352,
      y: bounds.height - height - 16,
      width,
      height,
    },
    bounds,
  );
}

function normalizeFrame(
  frame: IssuePreviewFrame,
  bounds: IssuePreviewBounds,
): IssuePreviewFrame {
  const availableWidth = Math.max(240, bounds.width - FRAME_MARGIN * 2);
  const availableHeight = Math.max(220, bounds.height - FRAME_MARGIN * 2);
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

function readStoredFrame(): IssuePreviewFrame | null {
  try {
    const raw = window.localStorage.getItem(FRAME_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<IssuePreviewFrame>;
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

function writeStoredFrame(frame: IssuePreviewFrame): void {
  try {
    window.localStorage.setItem(FRAME_STORAGE_KEY, JSON.stringify(frame));
  } catch {
    // localStorage may be disabled in embedded/private contexts.
  }
}

export function IssuePreview() {
  const store = usePolicyGraphStore();
  const previewIssueId = useStore(store, (s) => s.previewIssueId);
  const issue = useStore(store, (s) =>
    previewIssueId ? s.issues.get(previewIssueId) : undefined,
  );
  const documents = useStore(store, (s) => s.documents);
  const draftById = useStore(store, (s) => s.draftSolutionById);
  const tombstoned = useStore(store, (s) => s.tombstonedSolutionIds);
  const replaced = useStore(store, (s) => s.replacedSolutionIds);
  const draftSolutionIds = useStore(store, (s) => s.draftSolutionIds);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const interactionRef = useRef<IssuePreviewInteraction | null>(null);
  const [frame, setFrame] = useState<IssuePreviewFrame | null>(() => readStoredFrame());

  // ESC dismisses the drawer — keyboard parity with the close button so
  // power users don't have to mouse over to the corner.
  useEffect(() => {
    if (!issue) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") store.getState().setPreviewIssueId(null);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [issue, store]);

  const solutions = useMemo(() => {
    if (!issue) return [];
    return mergeIssueSolutions(issue, draftById, tombstoned, replaced);
  }, [issue, draftById, tombstoned, replaced]);

  useLayoutEffect(() => {
    if (!issue) return;
    setFrame((current) => {
      const bounds = getPreviewBounds(panelRef.current);
      return normalizeFrame(current ?? readStoredFrame() ?? defaultFrame(bounds), bounds);
    });
  }, [issue]);

  useEffect(() => {
    if (!issue) return;
    function onResize() {
      setFrame((current) => {
        const bounds = getPreviewBounds(panelRef.current);
        return normalizeFrame(current ?? defaultFrame(bounds), bounds);
      });
    }
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [issue]);

  useEffect(() => {
    if (!issue || !frame) return;
    writeStoredFrame(frame);
  }, [frame, issue]);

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
          ? {
              ...interaction.startFrame,
              x: interaction.startFrame.x + deltaX,
              y: interaction.startFrame.y + deltaY,
            }
          : {
              ...interaction.startFrame,
              width: interaction.startFrame.width + deltaX,
              height: interaction.startFrame.height + deltaY,
            };
      setFrame(normalizeFrame(nextFrame, interaction.bounds));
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
    (mode: IssuePreviewInteraction["mode"], event: ReactPointerEvent<HTMLElement>) => {
      if (event.button !== 0) return;
      event.preventDefault();
      event.stopPropagation();
      const bounds = getPreviewBounds(panelRef.current);
      const startFrame = normalizeFrame(frame ?? defaultFrame(bounds), bounds);
      interactionRef.current = {
        mode,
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

  if (!previewIssueId || !issue) return null;

  const sv = SEVERITY_VISUAL[issue.severity];
  const citations = issue.citations ?? [];
  const sourceDocs = issue.source_doc_ids
    .map((id) => documents.find((d) => d.id === id))
    .filter((d): d is NonNullable<typeof d> => Boolean(d));
  const frameStyle: CSSProperties = {
    borderLeftColor: sv.color,
    borderLeftWidth: 4,
    ...(frame
      ? {
          left: frame.x,
          top: frame.y,
          width: frame.width,
          height: frame.height,
        }
      : {
          bottom: 16,
          left: 352,
          width: DEFAULT_WIDTH,
          height: DEFAULT_HEIGHT,
        }),
  };

  return (
    <div
      ref={panelRef}
      data-testid="issue-preview"
      role="dialog"
      aria-label={`问题预览 ${issue.label}`}
      className="absolute z-40 flex min-h-0 flex-col overflow-hidden rounded-lg border bg-white p-3 shadow-xl backdrop-blur dark:bg-slate-950"
      style={frameStyle}
    >
      <div className="flex shrink-0 items-start justify-between gap-2">
        <div
          data-testid="issue-preview-drag-handle"
          className="-m-1 min-w-0 flex-1 cursor-move select-none rounded-md p-1 touch-none"
          title="拖动窗口"
          onPointerDown={(event) => beginInteraction("drag", event)}
        >
          <div className="flex items-center gap-1.5 text-[11px]">
            <span
              className="rounded px-1.5 py-0.5 font-medium text-white"
              style={{ backgroundColor: sv.color }}
            >
              {sv.label}
            </span>
            <span className="opacity-70">{STATUS_LABEL[issue.status]}</span>
            <GripHorizontal className="h-3.5 w-3.5 text-slate-300" aria-hidden />
          </div>
          <h3 className="mt-1 break-words text-sm font-semibold text-slate-900 dark:text-slate-100">
            {issue.label}
          </h3>
        </div>
        <button
          type="button"
          aria-label="关闭预览"
          title="关闭预览 (Esc)"
          className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
          onClick={() => store.getState().setPreviewIssueId(null)}
        >
          <X className="h-4 w-4" aria-hidden />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto pb-3 pr-2 text-sm">
        {issue.description ? (
          <section className="mb-3">
            <div className="mb-1 text-[11px] font-medium uppercase tracking-wide opacity-60">
              问题描述
            </div>
            <p className="whitespace-pre-wrap leading-snug text-slate-700 dark:text-slate-200">
              {issue.description}
            </p>
          </section>
        ) : null}

        {citations.length > 0 ? (
          <section className="mb-3 flex items-center justify-between rounded-md border border-sky-100 bg-sky-50/60 px-2 py-1 dark:border-sky-900 dark:bg-sky-950/30">
            <span className="text-xs font-medium text-sky-800 dark:text-sky-300">
              原文引用 · 点击跳转高亮
            </span>
            <CitationButton citations={citations} ariaLabelPrefix={`问题 ${issue.label}`} />
          </section>
        ) : null}

        <section className="mb-3">
          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide opacity-60">
            解决思路
          </div>
          {solutions.length > 0 ? (
            <ul className="mb-2 flex flex-col gap-2">
              {solutions.map((sol) => {
                const solCites = sol.citations ?? [];
                return (
                  <li
                    key={sol.id}
                    className="rounded-md border border-emerald-100 bg-emerald-50/50 px-2 py-1.5 dark:border-emerald-900/60 dark:bg-emerald-950/25"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-1">
                      <span className="text-xs font-semibold text-emerald-900 dark:text-emerald-100">
                        {sol.label}
                      </span>
                      <span className="flex shrink-0 flex-wrap items-center gap-1">
                        {draftSolutionIds.has(sol.id) ? (
                          <span className="rounded bg-amber-200 px-1 py-0.5 text-[9px] font-medium text-amber-950 dark:bg-amber-900/60 dark:text-amber-100">
                            未提交
                          </span>
                        ) : null}
                        <span className="text-[10px] uppercase tracking-wide text-emerald-700/80 dark:text-emerald-300/80">
                          {sol.status ?? "proposed"}
                        </span>
                      </span>
                    </div>
                    {sol.description ? (
                      <p className="mt-1 whitespace-pre-wrap text-xs leading-snug text-slate-700 dark:text-slate-200">
                        {sol.description}
                      </p>
                    ) : null}
                    {solCites.length > 0 ? (
                      <div className="mt-1 flex justify-end">
                        <CitationButton
                          citations={solCites}
                          ariaLabelPrefix={`方案 ${sol.label}`}
                        />
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          ) : null}
          {issue.resolution_notes ? (
            <p className="whitespace-pre-wrap leading-snug text-slate-700 dark:text-slate-200">
              {issue.resolution_notes}
            </p>
          ) : solutions.length === 0 ? (
            <p className="text-xs italic opacity-50">暂无 — 等待文献或访谈补充</p>
          ) : null}
        </section>

        {sourceDocs.length > 0 ? (
          <section>
            <div className="mb-1 text-[11px] font-medium uppercase tracking-wide opacity-60">
              源文献 ({sourceDocs.length})
            </div>
            <ul className="flex flex-col gap-0.5 text-xs">
              {sourceDocs.map((doc) => (
                <li key={doc.id} className="truncate text-slate-600 dark:text-slate-300">
                  · {doc.filename}
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </div>
      <button
        type="button"
        data-testid="issue-preview-resize-handle"
        aria-label="调整预览窗口大小"
        title="拖动调整大小"
        className="absolute bottom-1 right-1 flex h-6 w-6 cursor-nwse-resize touch-none items-end justify-end rounded text-slate-300 hover:bg-slate-100 hover:text-slate-500 dark:hover:bg-slate-800"
        onPointerDown={(event) => beginInteraction("resize", event)}
      >
        <Maximize2 className="h-3.5 w-3.5" aria-hidden />
      </button>
    </div>
  );
}
