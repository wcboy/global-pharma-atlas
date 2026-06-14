/**
 * SystemPromptInspector — operator-facing drawer that renders the layered
 * system prompt the BOT100 agent will see for a given context.
 *
 * Backed by POST /api/bot100/system-prompt/preview (added 2026-05-03).
 * Each layer is collapsible; tokens are summed in the header. Toggles let
 * the operator simulate compact mode and slash-expert routing without
 * actually sending a message.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Copy,
  Layers,
  RefreshCw,
  X,
} from "lucide-react";

import { fetchSystemPromptPreview, type Bot100Api } from "../api";
import type { ExpertInfo, SystemPromptPreview } from "../types";

interface Props {
  api: Bot100Api;
  experts: ExpertInfo[];
  open: boolean;
  onClose: () => void;
  /** Optional conv id forwarded so L8 can show the conv tag the live chat would. */
  convId?: string | null;
}

export function SystemPromptInspector({
  api,
  experts,
  open,
  onClose,
  convId,
}: Props) {
  const [preview, setPreview] = useState<SystemPromptPreview | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [compact, setCompact] = useState(false);
  const [slashExpert, setSlashExpert] = useState<string | null>(null);
  const [openLayers, setOpenLayers] = useState<Record<string, boolean>>({});
  const [copied, setCopied] = useState(false);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const p = await fetchSystemPromptPreview(api, {
        builder_compact: compact,
        slash_expert: slashExpert,
        conv_id: convId ?? null,
      });
      setPreview(p);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [api, compact, slashExpert, convId]);

  useEffect(() => {
    if (open) void reload();
  }, [open, reload]);

  const onCopy = useCallback(async () => {
    if (!preview) return;
    try {
      await navigator.clipboard.writeText(preview.joined);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked — silent */
    }
  }, [preview]);

  const totalTokens = useMemo(() => preview?.total_tokens ?? 0, [preview]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <button
        type="button"
        aria-label="关闭"
        className="absolute inset-0 bg-black/20 backdrop-blur-sm"
        onClick={onClose}
      />
      <aside className="relative w-full max-w-xl h-full bg-white/95 backdrop-blur-xl border-l border-[#b1b3a9]/20 shadow-2xl flex flex-col">
        {/* Header */}
        <header className="px-5 py-4 border-b border-[#b1b3a9]/15 flex items-start justify-between">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <Layers className="w-4 h-4 text-[#565e71]" aria-hidden />
              <h2 className="font-headline text-base italic font-medium text-[#31332c]">
                System Prompt Inspector
              </h2>
            </div>
            <p className="text-[10px] uppercase tracking-widest font-label text-[#8c8f85]">
              {preview
                ? `builder ${preview.builder_version} · ${preview.layers.length} layers · ${totalTokens.toLocaleString()} tokens`
                : "loading…"}
            </p>
            {preview?.disabled && (
              <p className="mt-1 text-[10.5px] text-orange-600 font-medium">
                ⚠ BOT100_DISABLE_PROMPT_BUILDER 已启用 — 实际请求会绕过 builder
              </p>
            )}
          </div>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => void reload()}
              className="p-1.5 rounded-md hover:bg-black/5 text-[#565e71]"
              title="重新加载"
              disabled={loading}
            >
              <RefreshCw
                className={`w-4 h-4 ${loading ? "animate-spin" : ""}`}
                aria-hidden
              />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-md hover:bg-black/5 text-[#565e71]"
              title="关闭"
            >
              <X className="w-4 h-4" aria-hidden />
            </button>
          </div>
        </header>

        {/* Controls */}
        <div className="px-5 py-3 border-b border-[#b1b3a9]/15 flex flex-wrap items-center gap-3 text-xs">
          <label className="flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={compact}
              onChange={(e) => setCompact(e.target.checked)}
              className="accent-[#565e71]"
            />
            <span className="text-[#31332c]">compact (skip L3/L5/L6)</span>
          </label>
          <label className="flex items-center gap-1.5">
            <span className="text-[#565e71]">slash:</span>
            <select
              value={slashExpert ?? ""}
              onChange={(e) => setSlashExpert(e.target.value || null)}
              className="rounded-md border border-[#b1b3a9]/30 bg-white/60 px-2 py-0.5 text-[12px]"
            >
              <option value="">— none —</option>
              {experts.map((e) => (
                <option key={e.expert_id} value={e.expert_id}>
                  /{e.expert_id}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => void onCopy()}
            disabled={!preview}
            className="ml-auto inline-flex items-center gap-1 px-2 py-1 rounded-md bg-[#31332c] text-white text-[11px] disabled:opacity-40 hover:bg-[#565e71]"
            title="复制完整 system prompt"
          >
            <Copy className="w-3 h-3" aria-hidden />
            {copied ? "已复制" : "复制全文"}
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto custom-scrollbar px-3 py-3 space-y-2">
          {error && (
            <div className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-[12px] text-red-700">
              {error}
            </div>
          )}
          {!error && preview?.layers.length === 0 && (
            <div className="text-[12px] text-[#8c8f85] px-3 py-2">无可用层</div>
          )}
          {preview?.layers.map((layer) => {
            const isOpen = openLayers[layer.name] ?? false;
            return (
              <div
                key={layer.name}
                className="rounded-lg border border-[#b1b3a9]/20 bg-white/60"
              >
                <button
                  type="button"
                  className="w-full px-3 py-2 flex items-center justify-between gap-2 text-left hover:bg-black/5 rounded-lg"
                  onClick={() =>
                    setOpenLayers((s) => ({ ...s, [layer.name]: !isOpen }))
                  }
                >
                  <div className="flex items-center gap-2 min-w-0">
                    {isOpen ? (
                      <ChevronDown className="w-3.5 h-3.5 text-[#565e71]" aria-hidden />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5 text-[#565e71]" aria-hidden />
                    )}
                    <code className="font-mono text-[12px] text-[#31332c]">
                      {layer.name}
                    </code>
                  </div>
                  <span className="text-[10px] uppercase tracking-wider font-label text-[#8c8f85]">
                    {layer.token_estimate.toLocaleString()} tok
                  </span>
                </button>
                {isOpen && (
                  <pre className="px-4 py-3 text-[11.5px] leading-relaxed text-[#31332c] whitespace-pre-wrap break-words border-t border-[#b1b3a9]/15 max-h-96 overflow-y-auto custom-scrollbar font-mono">
                    {layer.content}
                  </pre>
                )}
              </div>
            );
          })}
        </div>
      </aside>
    </div>
  );
}
