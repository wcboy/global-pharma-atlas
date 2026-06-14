import { useState } from "react";
import { AlertCircle, CheckCircle2, Download, Loader2 } from "lucide-react";

import { apiUrl } from "@/lib/apiBase";
import { useComparator } from "@/lib/comparatorContextValue";
import { useLocale } from "@/lib/localeContext";

import { buildCrossCountryExportPayload } from "./exportPayload";

interface ExportResponse {
  status: "success";
  file_name: string;
  file_path: string;
  rows_exported: number;
  exported_at: string;
  sheet_names: string[];
}

export function CrossCountryExportButton() {
  const { state } = useComparator();
  const { locale } = useLocale();
  const [exporting, setExporting] = useState(false);
  const [result, setResult] = useState<ExportResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const disabled = exporting || !state.drugId;

  const exportEvidence = async () => {
    if (!state.drugId || exporting) return;
    setExporting(true);
    setResult(null);
    setError(null);
    try {
      // T3.2: write-token. If BOT003_WRITE_TOKEN is set on the server, the
      // operator stores a matching token at localStorage["bot003.writeToken"];
      // we attach it as Bearer here. Unset = permissive default (server's
      // require_write_token decorator is a no-op when env is unset).
      const headers: Record<string, string> = {
        "Content-Type": "application/json",
      };
      const writeToken =
        typeof window !== "undefined"
          ? window.localStorage?.getItem("bot003.writeToken")?.trim() ?? ""
          : "";
      if (writeToken) {
        headers["Authorization"] = `Bearer ${writeToken}`;
      }

      const response = await fetch(apiUrl("/api/export/cross-country"), {
        method: "POST",
        headers,
        body: JSON.stringify(buildCrossCountryExportPayload(state)),
      });
      const body = await response.json().catch(() => null);
      if (!response.ok || body?.status !== "success") {
        if (body?.reason === "auth_required" || body?.reason === "auth_invalid") {
          throw new Error(
            `${body?.message ?? "Export requires auth."} Set the token via ` +
              "DevTools console: localStorage.setItem('bot003.writeToken', '<token>')",
          );
        }
        throw new Error(body?.message || `HTTP ${response.status}`);
      }
      setResult(body as ExportResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="glass-panel rounded-2xl px-4 py-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <div className="text-xs font-semibold uppercase tracking-wider text-[#8c8f85]">
          {locale === "zh" ? "证据导出" : "Evidence Export"}
        </div>
        <div className="mt-1 text-xs text-[#5e6058] truncate">
          {result
            ? `${result.file_name} · ${result.rows_exported} ${locale === "zh" ? "行" : "rows"}`
            : locale === "zh"
              ? "XLSX：合并明细 + 转换审计"
              : "XLSX: merged rows + conversion audit"}
        </div>
      </div>
      <div className="flex flex-col gap-1 sm:items-end">
        <button
          type="button"
          onClick={exportEvidence}
          disabled={disabled}
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-[#31332c] px-3 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-[#4a4d44] disabled:cursor-not-allowed disabled:opacity-40"
        >
          {exporting ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />}
          {exporting
            ? locale === "zh"
              ? "导出中"
              : "Exporting"
            : locale === "zh"
              ? "导出 XLSX"
              : "Export XLSX"}
        </button>
        {result && (
          <div className="flex max-w-full items-center gap-1 text-[11px] text-[#386641]">
            <CheckCircle2 size={13} className="shrink-0" />
            <span className="truncate font-mono">{result.file_path}</span>
          </div>
        )}
        {error && (
          <div className="flex max-w-full items-center gap-1 text-[11px] text-[#b42318]">
            <AlertCircle size={13} className="shrink-0" />
            <span className="truncate">{error}</span>
          </div>
        )}
      </div>
    </div>
  );
}
