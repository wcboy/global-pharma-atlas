/**
 * Cite-2: small "📑 N" badge mounted next to entities/relations/issues
 * that carry source-anchored citations. Clicking opens a floating
 * popover (CitationPopover) that lists each citation as a card; from
 * there the user can drill into the document viewer.
 *
 * Hidden when `citations.length === 0`. Stops propagation so clicking
 * the badge inside a list row doesn't also select the row.
 */

import { useState, type MouseEvent } from "react";
import type { Citation } from "../store";
import { CitationPopover } from "./CitationPopover";

export interface CitationButtonProps {
  citations: readonly Citation[];
  /** Optional: short label shown to screen readers, e.g. "实体 政府" */
  ariaLabelPrefix?: string;
}

export function CitationButton({ citations, ariaLabelPrefix }: CitationButtonProps) {
  const [open, setOpen] = useState(false);
  const count = citations.length;

  if (count === 0) return null;

  function handleClick(event: MouseEvent<HTMLButtonElement>) {
    event.stopPropagation();
    setOpen((prev) => !prev);
  }

  function handleClose() {
    setOpen(false);
  }

  const ariaLabel = ariaLabelPrefix
    ? `${ariaLabelPrefix} 引用原文 ${count} 条`
    : `查看 ${count} 条原文引用`;

  return (
    <span className="relative inline-block">
      <button
        type="button"
        onClick={handleClick}
        title={`查看 ${count} 条原文引用`}
        aria-label={ariaLabel}
        aria-expanded={open}
        className="inline-flex items-center gap-0.5 rounded-md border border-sky-300 bg-sky-50 px-1.5 py-0.5 text-[10px] font-medium text-sky-700 hover:bg-sky-100 dark:border-sky-700 dark:bg-sky-950/40 dark:text-sky-300 dark:hover:bg-sky-900/50"
      >
        <span aria-hidden>📑</span>
        <span>{count}</span>
      </button>
      {open ? (
        <CitationPopover citations={citations} onClose={handleClose} />
      ) : null}
    </span>
  );
}
