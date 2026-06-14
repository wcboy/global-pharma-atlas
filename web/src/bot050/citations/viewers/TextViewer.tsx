/**
 * Renders a text/markdown attachment with the cited segment wrapped in
 * a yellow `<mark>` and scrolled into view on mount.
 *
 * Highlight strategy:
 *   1. If the citation has explicit `offset_start`/`offset_end` AND
 *      the slice at those offsets matches the snippet, use the offsets.
 *   2. Otherwise fall back to a plain `indexOf(snippet)` — robust to
 *      text-extraction whitespace drift on the agent side.
 *   3. If neither hits, render the text un-highlighted with the snippet
 *      shown as a banner above so the user still sees the quote.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { fetchAttachmentText } from "../../chat/api";
import type { Attachment, Citation } from "../../store";

interface TextViewerProps {
  sceneId: string;
  attachment: Attachment;
  citation: Citation;
  kind: "text" | "markdown";
}

interface Highlight {
  start: number;
  end: number;
}

interface TextLoadState {
  key: string;
  text: string | null;
  error: string | null;
}

function locateHighlight(text: string, citation: Citation): Highlight | null {
  const snippet = citation.snippet;
  if (!snippet) return null;

  // 1. Explicit offsets — trust if they round-trip the snippet.
  if (
    typeof citation.offset_start === "number" &&
    typeof citation.offset_end === "number" &&
    citation.offset_start >= 0 &&
    citation.offset_end <= text.length &&
    citation.offset_start < citation.offset_end
  ) {
    const slice = text.slice(citation.offset_start, citation.offset_end);
    if (slice === snippet) {
      return { start: citation.offset_start, end: citation.offset_end };
    }
  }

  // 2. Fallback — plain search.
  const idx = text.indexOf(snippet);
  if (idx >= 0) return { start: idx, end: idx + snippet.length };

  return null;
}

export function TextViewer({ sceneId, attachment, citation }: TextViewerProps) {
  const loadKey = `${sceneId}:${attachment.id}`;
  const [loadState, setLoadState] = useState<TextLoadState>({
    key: loadKey,
    text: null,
    error: null,
  });
  const markRef = useRef<HTMLElement | null>(null);
  const currentLoad =
    loadState.key === loadKey ? loadState : { key: loadKey, text: null, error: null };

  useEffect(() => {
    let cancelled = false;
    fetchAttachmentText(sceneId, attachment.id)
      .then((body) => {
        if (!cancelled) setLoadState({ key: loadKey, text: body, error: null });
      })
      .catch((cause) => {
        if (!cancelled) {
          setLoadState({
            key: loadKey,
            text: null,
            error: cause instanceof Error ? cause.message : "下载失败",
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [sceneId, attachment.id, loadKey]);

  const highlight = useMemo(
    () => (currentLoad.text ? locateHighlight(currentLoad.text, citation) : null),
    [currentLoad.text, citation],
  );

  useEffect(() => {
    if (markRef.current) {
      markRef.current.scrollIntoView({ behavior: "auto", block: "center" });
    }
  }, [highlight]);

  if (currentLoad.error) {
    return <p className="text-xs text-red-600">加载失败：{currentLoad.error}</p>;
  }
  if (currentLoad.text === null) {
    return <p className="text-xs text-slate-500">加载中…</p>;
  }

  // No precise hit — show the snippet as a banner so the quote is still
  // visible above the un-highlighted body.
  if (!highlight) {
    return (
      <div className="flex flex-col gap-3">
        <div className="rounded-md border border-amber-200 bg-amber-50 px-2 py-1.5 text-xs text-amber-800 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
          <span className="font-semibold">📍 引用片段：</span>
          <span className="ml-1 italic">『{citation.snippet}』</span>
        </div>
        <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-relaxed text-slate-800 dark:text-slate-200">
          {currentLoad.text}
        </pre>
      </div>
    );
  }

  const before = currentLoad.text.slice(0, highlight.start);
  const middle = currentLoad.text.slice(highlight.start, highlight.end);
  const after = currentLoad.text.slice(highlight.end);

  return (
    <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-relaxed text-slate-800 dark:text-slate-200">
      {before}
      <mark
        ref={markRef}
        data-testid="citation-highlight"
        className="rounded bg-yellow-200 px-0.5 text-slate-900 dark:bg-yellow-700/70 dark:text-yellow-50"
      >
        {middle}
      </mark>
      {after}
    </pre>
  );
}
