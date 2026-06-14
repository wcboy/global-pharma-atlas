/**
 * FileList — right-sidebar attachment browser (Phase C Slice D).
 *
 * Lists every attachment of the active scene with size + uploaded_at.
 * Click a row → fetches blob then triggers a download via a temporary
 * `<a download>`. Trash icon → soft-delete after in-app confirm modal.
 *
 * Refresh trigger: scene switch refetches automatically; the manual
 * refresh button is the user's escape hatch after uploading via
 * ChatPanel (we don't push from there to avoid a store dependency).
 */

import { useCallback, useEffect, useState } from "react";
import { Download, FileText, RefreshCw, Trash2 } from "lucide-react";
import { useStore } from "zustand";
import {
  deleteAttachment,
  fetchAttachmentBlob,
  listAttachments,
  type AttachmentRead,
} from "../chat/api";
import { useDeleteConfirm } from "../components/deleteConfirmContext";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { parseBackendIso } from "../utils/datetime";

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function formatTime(iso: string): string {
  return parseBackendIso(iso).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function FileList() {
  const store = usePolicyGraphStore();
  const { requestDeleteConfirm } = useDeleteConfirm();
  const activeSceneId = useStore(store, (state) => state.activeSceneId);
  const [items, setItems] = useState<AttachmentRead[]>([]);
  const [totalBytes, setTotalBytes] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!activeSceneId) {
      setItems([]);
      setTotalBytes(0);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const env = await listAttachments(activeSceneId);
      setItems(env.items);
      setTotalBytes(env.total_bytes);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "拉取失败");
    } finally {
      setLoading(false);
    }
  }, [activeSceneId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function handleDownload(att: AttachmentRead) {
    try {
      const blob = await fetchAttachmentBlob(att.scene_id, att.id);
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

  async function handleDelete(att: AttachmentRead) {
    if (!activeSceneId) return;
    const ok = await requestDeleteConfirm({
      title: "删除文件？",
      body: `将删除「${att.filename}」。`,
    });
    if (!ok) return;
    try {
      await deleteAttachment(activeSceneId, att.id);
      await refresh();
    } catch (cause) {
      window.alert(
        `删除失败：${cause instanceof Error ? cause.message : String(cause)}`,
      );
    }
  }

  if (!activeSceneId) {
    return <p className="text-xs opacity-50">未选择场景。</p>;
  }

  return (
    <div className="flex flex-col gap-2 text-sm">
      <div className="flex items-center justify-between text-[11px] opacity-60">
        <span>
          {items.length === 0
            ? "尚未上传文件"
            : `${items.length} 个文件 · ${formatSize(totalBytes)}`}
        </span>
        <button
          type="button"
          aria-label="刷新文件列表"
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
        // Cap visible rows at ~7; extras scroll inside this box so the
        // sidebar height stays bounded and the canvas/toolbar layout
        // doesn't get pushed around by a long file list.
        <ul className="flex max-h-[280px] flex-col gap-1 overflow-y-auto pr-1">
          {items.map((att) => (
            <li
              key={att.id}
              className="group flex items-start gap-2 rounded-md border border-black/5 px-2 py-1.5 text-xs hover:bg-slate-50 dark:border-white/5 dark:hover:bg-slate-900"
            >
              <button
                type="button"
                aria-label={`下载 ${att.filename}`}
                onClick={() => handleDownload(att)}
                className="flex min-w-0 flex-1 items-start gap-2 text-left"
              >
                <FileText
                  className="mt-0.5 h-3 w-3 shrink-0 text-slate-400"
                  aria-hidden
                />
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{att.filename}</div>
                  <div className="text-[10px] opacity-60">
                    {formatSize(att.size_bytes)} · {formatTime(att.uploaded_at)}
                  </div>
                </div>
                <Download
                  className="mt-0.5 h-3 w-3 shrink-0 text-slate-400"
                  aria-hidden
                />
              </button>
              <button
                type="button"
                aria-label={`删除 ${att.filename}`}
                onClick={() => void handleDelete(att)}
                className="hidden text-slate-400 hover:text-red-600 group-hover:block"
              >
                <Trash2 className="h-3 w-3" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
