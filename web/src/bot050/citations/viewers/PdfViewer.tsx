/**
 * Lazy-loaded PDF renderer. Pulls pdfjs-dist's legacy ESM build because
 * it ships an inert worker fallback (we'd otherwise have to wire a
 * worker URL via Vite asset plumbing — out of scope for Cite-2).
 *
 * Renders every page to a <canvas>. Above the canvases we always show
 * the snippet as a banner so the user sees the quote even when we can't
 * map text-layer offsets back to a precise page highlight (a follow-up).
 */

import { useEffect, useRef, useState } from "react";
import { fetchAttachmentArrayBuffer } from "../../chat/api";
import type { Attachment, Citation } from "../../store";

interface PdfViewerProps {
  sceneId: string;
  attachment: Attachment;
  citation: Citation;
}

interface PdfViewport {
  width: number;
  height: number;
}

interface PdfPage {
  getViewport: (opts: { scale: number }) => PdfViewport;
  render: (opts: {
    canvasContext: CanvasRenderingContext2D;
    viewport: PdfViewport;
  }) => { promise: Promise<void> };
}

interface PdfDocument {
  numPages: number;
  getPage: (n: number) => Promise<PdfPage>;
}

interface PdfJsModule {
  getDocument: (src: { url: string } | { data: Uint8Array }) => {
    promise: Promise<PdfDocument>;
  };
  GlobalWorkerOptions: { workerSrc: string };
}

export function PdfViewer({ sceneId, attachment, citation }: PdfViewerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    let cancelled = false;
    async function render() {
      try {
        // Cast through unknown — pdfjs-dist ships its own loose types,
        // and we don't depend on more than getDocument() + page.render().
        const pdfjs = (await import(
          "pdfjs-dist/legacy/build/pdf.mjs"
        )) as unknown as PdfJsModule;
        // Disable the worker by pointing at a no-op URL — pdfjs falls
        // back to in-thread rendering. Slower but avoids a Vite asset
        // import dance just for Cite-2.
        try {
          pdfjs.GlobalWorkerOptions.workerSrc = "";
        } catch {
          // ignore — older pdfjs builds throw on assignment.
        }

        const data = new Uint8Array(await fetchAttachmentArrayBuffer(sceneId, attachment.id));
        // pdfjs accepts `{ data: Uint8Array }`; bundled typings are incomplete.
        const doc = await pdfjs.getDocument({ data }).promise;
        if (cancelled) return;

        const container = containerRef.current;
        if (!container) return;
        // Clear in case StrictMode invokes the effect twice.
        container.innerHTML = "";

        for (let pageNum = 1; pageNum <= doc.numPages; pageNum++) {
          const page = await doc.getPage(pageNum);
          if (cancelled) return;
          const viewport = page.getViewport({ scale: 1.25 });
          const canvas = document.createElement("canvas");
          canvas.width = viewport.width;
          canvas.height = viewport.height;
          canvas.className =
            "mx-auto mb-4 max-w-full border border-slate-200 dark:border-slate-700";
          const ctx = canvas.getContext("2d");
          if (!ctx) continue;
          container.appendChild(canvas);
          await page.render({ canvasContext: ctx, viewport }).promise;
          if (cancelled) return;
        }
        setStatus("ready");
      } catch (cause) {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "PDF 渲染失败");
        setStatus("error");
      }
    }
    void render();
    return () => {
      cancelled = true;
    };
  }, [sceneId, attachment.id]);

  return (
    <div className="flex flex-col gap-3">
      <div className="rounded-md border border-amber-200 bg-amber-50 px-2 py-1.5 text-xs text-amber-800 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
        <span className="font-semibold">📍 引用片段：</span>
        <span className="ml-1 italic">『{citation.snippet}』</span>
      </div>
      {status === "loading" ? (
        <p className="text-xs text-slate-500">渲染中…</p>
      ) : null}
      {status === "error" ? (
        <p className="text-xs text-red-600">渲染失败：{error}</p>
      ) : null}
      <div ref={containerRef} className="flex flex-col items-center" />
    </div>
  );
}
