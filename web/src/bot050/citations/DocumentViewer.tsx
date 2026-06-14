/**
 * Full-screen-ish modal that renders a chat attachment with the cited
 * segment highlighted. Branches on `mime_type`:
 *
 *   text/plain | text/markdown | text/*  → TextViewer (eager)
 *   application/pdf                       → PdfViewer (lazy)
 *   docx                                  → DocxViewer (lazy)
 *   audio/*                               → AudioTranscriptViewer (eager;
 *                                            looks for sibling .txt
 *                                            transcript Cite-3 ships)
 *   anything else                         → unsupported placeholder
 *
 * PDF + DOCX are lazy-loaded via React.lazy + dynamic import so the
 * initial bundle stays slim — pdfjs-dist alone is ~2MB.
 */

import { Suspense, lazy, useEffect } from "react";
import { useStore } from "zustand";
import { fetchAttachmentBlob } from "../chat/api";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import type { Citation } from "../store";
import { pickKind } from "./documentKind";
import { TextViewer } from "./viewers/TextViewer";
import { AudioTranscriptViewer } from "./viewers/AudioTranscriptViewer";

const PdfViewer = lazy(() =>
  import("./viewers/PdfViewer").then((m) => ({ default: m.PdfViewer })),
);
const DocxViewer = lazy(() =>
  import("./viewers/DocxViewer").then((m) => ({ default: m.DocxViewer })),
);

export interface DocumentViewerProps {
  citation: Citation;
  onClose: () => void;
}

export function DocumentViewer({ citation, onClose }: DocumentViewerProps) {
  const store = usePolicyGraphStore();
  const attachments = useStore(store, (state) => state.attachments);
  const sceneId = useStore(store, (state) => state.activeSceneId);
  const att = attachments.get(citation.doc_id);

  useEffect(() => {
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [onClose]);

  const kind = pickKind(att);
  const canDownload = Boolean(sceneId && att);

  async function downloadActiveAttachment() {
    if (!sceneId || !att) return;
    try {
      const blob = await fetchAttachmentBlob(sceneId, att.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = att.filename;
      a.rel = "noopener";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      window.alert(
        `下载失败：${cause instanceof Error ? cause.message : String(cause)}`,
      );
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="原文预览"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      onClick={onClose}
    >
      <div
        className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-lg bg-white shadow-2xl dark:bg-slate-900"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="flex items-center justify-between border-b border-slate-200 px-4 py-2 dark:border-slate-700">
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-sm font-semibold text-slate-800 dark:text-slate-200">
              {att?.filename ?? `附件 ${citation.doc_id.slice(0, 8)}…`}
            </h2>
            <p className="truncate text-[11px] text-slate-500">
              {att?.mime_type ?? "未知类型"}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {canDownload ? (
              <button
                type="button"
                className="rounded-md border border-slate-200 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                onClick={() => void downloadActiveAttachment()}
              >
                下载
              </button>
            ) : null}
            <button
              type="button"
              aria-label="关闭预览"
              className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
              onClick={onClose}
            >
              ×
            </button>
          </div>
        </header>
        <div className="flex-1 overflow-auto p-4 text-sm">
          {!att ? (
            <p className="text-slate-500">附件不在当前场景中，无法预览。</p>
          ) : !sceneId ? (
            <p className="text-slate-500">未选中场景。</p>
          ) : kind === "text" || kind === "markdown" ? (
            <TextViewer
              sceneId={sceneId}
              attachment={att}
              citation={citation}
              kind={kind}
            />
          ) : kind === "pdf" ? (
            <Suspense fallback={<ViewerSpinner label="加载 PDF 渲染器…" />}>
              <PdfViewer
                sceneId={sceneId}
                attachment={att}
                citation={citation}
              />
            </Suspense>
          ) : kind === "docx" ? (
            <Suspense fallback={<ViewerSpinner label="加载 Word 渲染器…" />}>
              <DocxViewer
                sceneId={sceneId}
                attachment={att}
                citation={citation}
              />
            </Suspense>
          ) : kind === "audio" ? (
            <AudioTranscriptViewer
              sceneId={sceneId}
              attachment={att}
              citation={citation}
            />
          ) : (
            <UnsupportedPlaceholder
              canDownload={canDownload}
              onDownload={() => void downloadActiveAttachment()}
            />
          )}
        </div>
      </div>
    </div>
  );
}

function ViewerSpinner({ label }: { label: string }) {
  return (
    <div className="flex h-32 items-center justify-center text-xs text-slate-500">
      <span className="mr-2 inline-block h-3 w-3 animate-spin rounded-full border-2 border-slate-300 border-t-sky-500" />
      {label}
    </div>
  );
}

function UnsupportedPlaceholder({
  canDownload,
  onDownload,
}: {
  canDownload: boolean;
  onDownload: () => void;
}) {
  return (
    <div className="flex flex-col items-center gap-2 py-8 text-center text-slate-500">
      <p>暂不支持预览此文件类型。</p>
      {canDownload ? (
        <button
          type="button"
          className="text-sky-600 hover:underline dark:text-sky-400"
          onClick={onDownload}
        >
          下载查看
        </button>
      ) : null}
    </div>
  );
}
