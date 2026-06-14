/**
 * Floating panel that lists each citation as a card. Shows the
 * source attachment filename + a truncated snippet preview; clicking
 * "▸ 展开原文" opens the full document viewer with the cited segment
 * scrolled into view + highlighted.
 *
 * Positioning: absolutely positioned beneath the trigger button (its
 * parent is `position: relative`). No floating-ui dep — overkill for a
 * popover that always opens downward-right.
 *
 * Dismissal: click outside, Escape, or close button.
 */

import { useEffect, useRef, useState } from "react";
import { useStore } from "zustand";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import type { Citation } from "../store";
import { DocumentViewer } from "./DocumentViewer";

export interface CitationPopoverProps {
  citations: readonly Citation[];
  onClose: () => void;
}

function truncate(text: string, max = 140): string {
  if (text.length <= max) return text;
  return `${text.slice(0, max).trimEnd()}…`;
}

export function CitationPopover({ citations, onClose }: CitationPopoverProps) {
  const store = usePolicyGraphStore();
  const attachments = useStore(store, (state) => state.attachments);
  const ref = useRef<HTMLDivElement | null>(null);
  const [activeIndex, setActiveIndex] = useState<number | null>(null);

  useEffect(() => {
    function handleDocumentClick(event: MouseEvent) {
      if (!ref.current) return;
      if (event.target instanceof Node && ref.current.contains(event.target)) return;
      onClose();
    }
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("mousedown", handleDocumentClick);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleDocumentClick);
      document.removeEventListener("keydown", handleKey);
    };
  }, [onClose]);

  const activeCitation = activeIndex !== null ? citations[activeIndex] : null;

  return (
    <>
      <div
        ref={ref}
        role="dialog"
        aria-label="原文引用列表"
        className="absolute right-0 top-full z-30 mt-1 w-80 max-w-[90vw] rounded-lg border border-slate-200 bg-white p-2 shadow-lg dark:border-slate-700 dark:bg-slate-900"
        // Stop clicks inside the popover from bubbling up to row-level
        // selection handlers.
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-slate-100 pb-1.5 dark:border-slate-800">
          <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
            原文引用 · {citations.length}
          </span>
          <button
            type="button"
            aria-label="关闭"
            className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
            onClick={onClose}
          >
            ×
          </button>
        </div>
        <ul className="mt-1 flex max-h-72 flex-col gap-1 overflow-y-auto">
          {citations.map((citation, index) => {
            const att = attachments.get(citation.doc_id);
            const filename = att?.filename ?? `附件 ${citation.doc_id.slice(0, 8)}…`;
            return (
              <li
                key={`${citation.doc_id}-${index}`}
                className="rounded-md border border-slate-100 bg-slate-50 p-2 text-xs dark:border-slate-800 dark:bg-slate-950/40"
              >
                <div className="truncate font-medium text-slate-800 dark:text-slate-200">
                  {filename}
                </div>
                <p className="mt-0.5 text-[11px] leading-snug text-slate-600 dark:text-slate-400">
                  {truncate(citation.snippet)}
                </p>
                {citation.note ? (
                  <p className="mt-0.5 text-[10px] italic text-slate-500 dark:text-slate-500">
                    备注：{citation.note}
                  </p>
                ) : null}
                <button
                  type="button"
                  className="mt-1 text-[11px] font-medium text-sky-600 hover:underline dark:text-sky-400"
                  onClick={() => setActiveIndex(index)}
                  disabled={!att}
                  title={att ? undefined : "源附件已被删除，无法预览"}
                >
                  {att ? "▸ 展开原文" : "源附件不可用"}
                </button>
              </li>
            );
          })}
        </ul>
      </div>
      {activeCitation ? (
        <DocumentViewer
          citation={activeCitation}
          onClose={() => setActiveIndex(null)}
        />
      ) : null}
    </>
  );
}
