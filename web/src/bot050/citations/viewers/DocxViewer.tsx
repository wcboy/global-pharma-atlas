/**
 * Lazy-loaded DOCX renderer. mammoth converts the docx to HTML; we
 * inject it via dangerouslySetInnerHTML — this is acceptable here ONLY
 * because mammoth's output is structurally constrained (paragraphs,
 * runs, tables; no scripts), but we still strip <script>/<iframe> nodes
 * defensively after the fact.
 *
 * Snippet highlight: walk text nodes after render, find the snippet,
 * wrap the matching range in a <mark> and scroll into view. If the
 * snippet doesn't appear (text-extraction drift), fall back to showing
 * it as a banner above the body.
 */

import DOMPurify from "dompurify";
import { useEffect, useRef, useState } from "react";
import { fetchAttachmentArrayBuffer } from "../../chat/api";
import type { Attachment, Citation } from "../../store";

interface DocxViewerProps {
  sceneId: string;
  attachment: Attachment;
  citation: Citation;
}

interface MammothModule {
  convertToHtml: (input: { arrayBuffer: ArrayBuffer }) => Promise<{
    value: string;
    messages: unknown[];
  }>;
}

function highlightSnippet(root: HTMLElement, snippet: string): boolean {
  if (!snippet) return false;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let node: Node | null = walker.nextNode();
  while (node) {
    const text = node.nodeValue ?? "";
    const idx = text.indexOf(snippet);
    if (idx >= 0 && node.parentNode) {
      const before = document.createTextNode(text.slice(0, idx));
      const middle = document.createElement("mark");
      middle.dataset.testid = "citation-highlight";
      middle.className =
        "rounded bg-yellow-200 px-0.5 text-slate-900 dark:bg-yellow-700/70 dark:text-yellow-50";
      middle.textContent = snippet;
      const after = document.createTextNode(text.slice(idx + snippet.length));
      const parent = node.parentNode;
      parent.insertBefore(before, node);
      parent.insertBefore(middle, node);
      parent.insertBefore(after, node);
      parent.removeChild(node);
      middle.scrollIntoView({ behavior: "auto", block: "center" });
      return true;
    }
    node = walker.nextNode();
  }
  return false;
}

function stripDangerous(root: HTMLElement) {
  // Defense in depth — mammoth doesn't emit these, but a malformed
  // docx could still surprise us.
  for (const el of Array.from(root.querySelectorAll("script, iframe"))) {
    el.remove();
  }
}

export function DocxViewer({ sceneId, attachment, citation }: DocxViewerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [highlighted, setHighlighted] = useState<boolean>(false);

  useEffect(() => {
    let cancelled = false;
    async function run() {
      try {
        const mammoth = (await import("mammoth/mammoth.browser")) as unknown as
          | MammothModule
          | { default: MammothModule };
        const mod = (
          "default" in mammoth ? mammoth.default : mammoth
        ) as MammothModule;
        const arrayBuffer = await fetchAttachmentArrayBuffer(sceneId, attachment.id);
        if (cancelled) return;
        const result = await mod.convertToHtml({ arrayBuffer });
        if (cancelled) return;
        const container = containerRef.current;
        if (!container) return;
        // T4.3: DOMPurify before injection — blocks onerror/onclick/data: URIs
        // that stripDangerous alone cannot catch (e.g. <img onerror=...>).
        container.innerHTML = DOMPurify.sanitize(result.value, { USE_PROFILES: { html: true } });
        stripDangerous(container);
        const ok = highlightSnippet(container, citation.snippet);
        setHighlighted(ok);
        setStatus("ready");
      } catch (cause) {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "DOCX 渲染失败");
        setStatus("error");
      }
    }
    void run();
    return () => {
      cancelled = true;
    };
  }, [sceneId, attachment.id, citation.snippet]);

  return (
    <div className="flex flex-col gap-3">
      {!highlighted ? (
        <div className="rounded-md border border-amber-200 bg-amber-50 px-2 py-1.5 text-xs text-amber-800 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
          <span className="font-semibold">📍 引用片段：</span>
          <span className="ml-1 italic">『{citation.snippet}』</span>
        </div>
      ) : null}
      {status === "loading" ? (
        <p className="text-xs text-slate-500">加载中…</p>
      ) : null}
      {status === "error" ? (
        <p className="text-xs text-red-600">渲染失败：{error}</p>
      ) : null}
      <div
        ref={containerRef}
        className="prose prose-sm max-w-none text-slate-800 dark:prose-invert dark:text-slate-200"
      />
    </div>
  );
}
