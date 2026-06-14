import { useMemo, useState } from "react";
import { Download, X } from "lucide-react";
import { useApiClient } from "../context/apiContextValue";
import { ApiError } from "../api/errors";
import type { Issue, Severity } from "../store";
import { SEVERITY_VISUAL } from "../canvas/issueVisuals";

export type ExportFormat = "docx" | "pdf" | "csv" | "html";
type HtmlLayout = "brief" | "detailed";

const FORMAT_LABEL: Record<ExportFormat, string> = {
  docx: "Word (.docx)",
  pdf: "PDF (.pdf)",
  csv: "CSV (.csv)",
  html: "HTML 场景快照 (.html)",
};

const FORMAT_HELP: Record<ExportFormat, string> = {
  docx: "紧凑版可编辑汇编，问题、方案、来源文件在同一块内呈现。",
  pdf: "由同一份 Word 版转换，排版与 docx 保持一致（需服务器装 LibreOffice）。",
  csv: "一行一个问题，文件名分号分隔；动态展开 solution 列。",
  html: "离线交互图谱，保留拖动、悬停、选中和右侧详情，不连接 API。",
};

/**
 * Trigger a browser download for an in-memory blob. Side-effect-heavy
 * (touches DOM + URL global) — exposed as a prop on the modal so the
 * vitest harness can swap it out.
 */
function defaultTriggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export interface IssueExportModalProps {
  sceneId: string;
  issues: Issue[];
  onClose: () => void;
  /** Override for tests; defaults to ``defaultTriggerDownload``. */
  triggerDownload?: (blob: Blob, filename: string) => void;
}

export function IssueExportModal({
  sceneId,
  issues,
  onClose,
  triggerDownload = defaultTriggerDownload,
}: IssueExportModalProps) {
  const api = useApiClient();
  const [format, setFormat] = useState<ExportFormat>("docx");
  const [htmlLayout, setHtmlLayout] = useState<HtmlLayout>("brief");
  const [scope, setScope] = useState<"all" | "select">("all");
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Sort the picker the same way IssuesPanel does — severity ASC then
  // created_at — so the user sees the familiar order.
  const sortedIssues = useMemo(() => {
    const rank: Record<Severity, number> = { critical: 0, high: 1, medium: 2, low: 3 };
    return [...issues].sort((a, b) => {
      const sevDiff = rank[a.severity] - rank[b.severity];
      if (sevDiff !== 0) return sevDiff;
      return a.created_at.localeCompare(b.created_at);
    });
  }, [issues]);

  const isSceneSnapshot = format === "html";
  const canExport =
    !busy &&
    (isSceneSnapshot ||
      (issues.length > 0 &&
        (scope === "all" || (scope === "select" && selected.size > 0))));

  function toggleIssue(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function selectAll() {
    setSelected(new Set(sortedIssues.map((i) => i.id)));
  }

  function clearSelection() {
    setSelected(new Set());
  }

  async function handleExport() {
    setBusy(true);
    setError(null);
    try {
      const { blob, filename } = isSceneSnapshot
        ? await api.exportSceneSnapshotHtml({ sceneId, layout: htmlLayout })
        : await api.exportIssues({
            sceneId,
            format,
            issueIds: scope === "select" ? Array.from(selected) : undefined,
          });
      triggerDownload(blob, filename);
      onClose();
    } catch (err) {
      // Translate typed export dependency failures into actionable
      // Chinese hints rather than dumping the raw error_code.
      let msg = err instanceof Error ? err.message : String(err);
      if (err instanceof ApiError) {
        if (err.errorCode === "SOFFICE_UNAVAILABLE") {
          msg = "服务器未安装 LibreOffice，无法生成 PDF。请改选 Word 或 CSV，或联系管理员安装。";
        }
      }
      setError(msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="export-modal-title"
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/40 backdrop-blur-sm"
      onClick={(event) => {
        if (event.target === event.currentTarget && !busy) onClose();
      }}
    >
      <div className="flex w-[min(520px,92vw)] flex-col gap-4 rounded-lg border border-black/10 bg-white p-5 shadow-xl dark:border-white/10 dark:bg-slate-900">
        <div className="flex items-center justify-between">
          <h2
            id="export-modal-title"
            className="text-sm font-semibold"
          >
            导出专家评估材料
          </h2>
          <button
            type="button"
            aria-label="关闭"
            className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
            onClick={onClose}
            disabled={busy}
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        <fieldset className="flex flex-col gap-1.5">
          <legend className="text-xs font-medium opacity-70">导出格式</legend>
          <div className="flex flex-col gap-1">
            {(Object.keys(FORMAT_LABEL) as ExportFormat[]).map((f) => (
              <label
                key={f}
                className="flex cursor-pointer items-start gap-2 rounded-md border border-transparent p-2 hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <input
                  type="radio"
                  name="format"
                  value={f}
                  checked={format === f}
                  onChange={() => setFormat(f)}
                  className="mt-0.5"
                />
                <div className="flex flex-col">
                  <span className="text-xs font-medium">{FORMAT_LABEL[f]}</span>
                  <span className="text-[10px] opacity-60">{FORMAT_HELP[f]}</span>
                </div>
              </label>
            ))}
          </div>
        </fieldset>

        {isSceneSnapshot ? (
          <fieldset className="flex flex-col gap-1.5">
            <legend className="text-xs font-medium opacity-70">页面布局</legend>
            <div className="grid grid-cols-2 gap-2">
              <label className="flex cursor-pointer flex-col gap-1 rounded-md border border-black/10 p-2 text-xs hover:bg-slate-50 dark:border-white/10 dark:hover:bg-slate-800">
                <span className="flex items-center gap-1.5 font-medium">
                  <input
                    type="radio"
                    name="html-layout"
                    value="brief"
                    checked={htmlLayout === "brief"}
                    onChange={() => setHtmlLayout("brief")}
                  />
                  专家速读版
                </span>
                <span className="text-[10px] opacity-60">大画布优先，适合快速筛查节点关系。</span>
              </label>
              <label className="flex cursor-pointer flex-col gap-1 rounded-md border border-black/10 p-2 text-xs hover:bg-slate-50 dark:border-white/10 dark:hover:bg-slate-800">
                <span className="flex items-center gap-1.5 font-medium">
                  <input
                    type="radio"
                    name="html-layout"
                    value="detailed"
                    checked={htmlLayout === "detailed"}
                    onChange={() => setHtmlLayout("detailed")}
                  />
                  全量审阅版
                </span>
                <span className="text-[10px] opacity-60">详情面板更宽，保留引用片段和来源细节。</span>
              </label>
            </div>
          </fieldset>
        ) : (
          <fieldset className="flex flex-col gap-1.5">
            <legend className="text-xs font-medium opacity-70">范围</legend>
            <div className="flex gap-2">
              <label className="flex cursor-pointer items-center gap-1.5 text-xs">
                <input
                  type="radio"
                  name="scope"
                  value="all"
                  checked={scope === "all"}
                  onChange={() => setScope("all")}
                />
                全部问题（{issues.length}）
              </label>
              <label className="flex cursor-pointer items-center gap-1.5 text-xs">
                <input
                  type="radio"
                  name="scope"
                  value="select"
                  checked={scope === "select"}
                  onChange={() => setScope("select")}
                />
                选择问题
              </label>
            </div>

            {scope === "select" ? (
              <div className="flex flex-col gap-1 rounded-md border border-black/10 p-2 dark:border-white/10">
                <div className="flex items-center justify-between text-[10px] opacity-60">
                  <span>已选 {selected.size} / {sortedIssues.length}</span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      className="hover:underline"
                      onClick={selectAll}
                    >
                      全选
                    </button>
                    <button
                      type="button"
                      className="hover:underline"
                      onClick={clearSelection}
                    >
                      清空
                    </button>
                  </div>
                </div>
                <ul className="max-h-56 overflow-y-auto">
                  {sortedIssues.map((issue) => (
                    <li key={issue.id}>
                      <label className="flex cursor-pointer items-center gap-2 rounded p-1 text-xs hover:bg-slate-50 dark:hover:bg-slate-800">
                        <input
                          type="checkbox"
                          checked={selected.has(issue.id)}
                          onChange={() => toggleIssue(issue.id)}
                        />
                        <span
                          className="inline-block h-2 w-2 shrink-0 rounded-full"
                          style={{ backgroundColor: SEVERITY_VISUAL[issue.severity].color }}
                          title={SEVERITY_VISUAL[issue.severity].label}
                        />
                        <span className="truncate">{issue.label}</span>
                      </label>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </fieldset>
        )}

        {error ? (
          <div
            role="alert"
            className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-800 dark:bg-red-950/40 dark:text-red-300"
          >
            {error}
          </div>
        ) : null}

        <div className="flex justify-end gap-2 border-t border-black/10 pt-3 dark:border-white/10">
          <button
            type="button"
            className="rounded-md border border-black/10 px-3 py-1.5 text-xs hover:bg-slate-50 dark:border-white/10 dark:hover:bg-slate-800"
            onClick={onClose}
            disabled={busy}
          >
            取消
          </button>
          <button
            type="button"
            className="inline-flex items-center gap-1.5 rounded-md bg-amber-600 px-3 py-1.5 text-xs text-white hover:bg-amber-700 disabled:opacity-40"
            onClick={() => void handleExport()}
            disabled={!canExport}
          >
            <Download className="h-3.5 w-3.5" aria-hidden />
            {busy ? "导出中…" : "导出并下载"}
          </button>
        </div>
      </div>
    </div>
  );
}
