/**
 * AgentsPanel — main BOT100 chat surface, mounted in App.tsx when
 * `activeModule === "agents"`. Three columns:
 *   ┌─────────────┬───────────────────────────────────┬─────────┐
 *   │ Sessions    │  Header                           │ Tools   │
 *   │  (sidebar)  │  Messages (per active session)    │ (rail)  │
 *   │             │  Input (TokenRing|textarea|files) │         │
 *   └─────────────┴───────────────────────────────────┴─────────┘
 *
 * State lives in `useConversationStore` (Zustand) — each conversation
 * owns its own slice (turns, streaming flag, AbortController, files,
 * token estimate). Switching sessions just flips activeConvId; in-flight
 * streams keep accumulating into their own slice in the background.
 *
 * Network is abstracted by `useConversationActions` (hooks.ts).
 */

import {
  type FormEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Bot, Check, Layers, Loader2, Pencil, RotateCcw, Send, ServerCrash, Sparkles, Square, Wrench, X } from "lucide-react";

import {
  fetchExperts,
  fetchHealth,
  fetchProviders,
  fetchTools,
  type Bot100Api,
} from "./api";
import { FileUploader } from "./components/FileUploader";
import { MessageMarkdown } from "./components/MessageMarkdown";
import { ProviderSelector } from "./components/ProviderSelector";
import { SessionSidebar } from "./components/SessionSidebar";
import { SlashCommandMenu } from "./components/SlashCommandMenu";
import { buildSlashEntries, type SlashEntry } from "./components/slashEntries";
import { SystemPromptInspector } from "./components/SystemPromptInspector";
import { TokenRingChart } from "./components/TokenRingChart";
import { ToolCallCard } from "./components/ToolCallCard";
import { useConversationActions } from "./hooks";
import { useConversationStore } from "./store";
import type {
  ChatTurn,
  ExpertInfo,
  HealthSnapshot,
  ProviderInfo,
  ToolInfo,
} from "./types";

interface Props {
  apiBaseUrl: string;
}

const PROVIDER_STORAGE_KEY = "bot100.chat.provider";

function loadStoredProvider(): string | null {
  try {
    return localStorage.getItem(PROVIDER_STORAGE_KEY);
  } catch {
    return null;
  }
}
function storeProvider(tag: string | null): void {
  try {
    if (tag) localStorage.setItem(PROVIDER_STORAGE_KEY, tag);
    else localStorage.removeItem(PROVIDER_STORAGE_KEY);
  } catch {
    /* ignore */
  }
}

export function AgentsPanel({ apiBaseUrl }: Props) {
  const api: Bot100Api = useMemo(() => ({ baseUrl: apiBaseUrl }), [apiBaseUrl]);
  const actions = useConversationActions(apiBaseUrl);

  // Bootstrap data (server health + tool/expert/provider lists)
  const [health, setHealth] = useState<HealthSnapshot | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [experts, setExperts] = useState<ExpertInfo[]>([]);
  const [chosenProvider, setChosenProvider] = useState<string | null>(loadStoredProvider());
  const [slashIdx, setSlashIdx] = useState(0);
  /** Draft when no conversation is active (e.g. empty history); avoids controlled textarea swallowing input. */
  const [orphanDraft, setOrphanDraft] = useState("");
  const [inspectorOpen, setInspectorOpen] = useState(false);
  /** Turn currently in inline-edit mode (one at a time). */
  const [editingTurnId, setEditingTurnId] = useState<string | null>(null);

  // Per-session state from the store
  const activeConvId = useConversationStore((s) => s.activeConvId);
  const activeConv = useConversationStore((s) =>
    s.activeConvId ? s.conversations[s.activeConvId] : null,
  );

  const turns = useMemo(() => activeConv?.turns ?? [], [activeConv?.turns]);
  const streaming = activeConv?.streaming ?? false;
  const input = activeConvId ? (activeConv?.inputDraft ?? "") : orphanDraft;
  const tokenEstimate = activeConv?.tokenEstimate ?? null;

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const tokenDebounceRef = useRef<number | null>(null);

  /** Changes when turn text, thinking, tools, or streaming state changes — not just turns.length. */
  const tokenContextKey = useMemo(() => {
    let h = 0 >>> 0;
    for (const t of turns) {
      h = (Math.imul(h, 31) + t.text.length + Math.imul(t.thinking.length, 7)) >>> 0;
      h ^= t.isStreaming ? 0x9e3779b1 : 0;
      for (const c of t.toolCalls) {
        h = (Math.imul(h, 31) + c.name.length) >>> 0;
        h ^= c.result ? 0xdeadbeef : 0;
        if (c.result?.output != null) {
          try {
            h = (h + JSON.stringify(c.result.output).length) >>> 0;
          } catch {
            h = (h + 1) >>> 0;
          }
        }
      }
    }
    return `${turns.length}|${h}|${streaming ? 1 : 0}`;
  }, [turns, streaming]);

  // Slash menu derivation (unchanged from previous version)
  const slashOpen = useMemo(() => {
    const trimmed = input.trimStart();
    return trimmed.startsWith("/") && !trimmed.slice(1).includes(" ");
  }, [input]);
  const slashQuery = useMemo(() => {
    const trimmed = input.trimStart();
    if (!trimmed.startsWith("/")) return "";
    const after = trimmed.slice(1);
    const sp = after.indexOf(" ");
    return sp === -1 ? after : after.slice(0, sp);
  }, [input]);
  const slashEntries = useMemo(
    () => (slashOpen ? buildSlashEntries(experts, slashQuery) : []),
    [slashOpen, experts, slashQuery],
  );
  useEffect(() => {
    setSlashIdx(0);
  }, [slashEntries.length]);

  // ── Boot: parallel fetch of server bootstrap + conversations list ───
  useEffect(() => {
    let cancelled = false;
    async function boot() {
      try {
        const [h, p, t, e, list] = await Promise.all([
          fetchHealth(api),
          fetchProviders(api),
          fetchTools(api),
          fetchExperts(api).catch(() => [] as ExpertInfo[]),
          actions.refreshList().catch(() => []),
        ]);
        if (cancelled) return;
        setHealth(h);
        setProviders(p);
        setTools(t);
        setExperts(e);
        if (!chosenProvider) {
          const def = p.find((x) => x.is_default && x.has_key);
          const first = p.find((x) => x.has_key);
          setChosenProvider(def?.tag ?? first?.tag ?? null);
        }
        // Auto-select most recent conversation if any
        if (list.length > 0 && !useConversationStore.getState().activeConvId) {
          await actions.switchTo(list[0].conv_id);
        }
      } catch (err) {
        if (!cancelled) {
          setHealthError(err instanceof Error ? err.message : String(err));
        }
      }
    }
    void boot();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api]);

  useEffect(() => {
    storeProvider(chosenProvider);
  }, [chosenProvider]);

  // Auto-scroll on new content
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns]);

  // ── Token estimate (debounced 200ms) ────────────────────────────────
  useEffect(() => {
    if (!activeConvId) return;
    if (tokenDebounceRef.current) {
      window.clearTimeout(tokenDebounceRef.current);
    }
    tokenDebounceRef.current = window.setTimeout(() => {
      void actions.refreshTokenEstimate(activeConvId, input, chosenProvider);
    }, 200);
    return () => {
      if (tokenDebounceRef.current) window.clearTimeout(tokenDebounceRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeConvId, input, chosenProvider, tokenContextKey]);

  // ── Handlers ────────────────────────────────────────────────────────
  const handleNewSession = useCallback(async () => {
    setOrphanDraft("");
    await actions.newConversation({
      provider: chosenProvider,
      title: "新对话",
    });
    await actions.refreshList();
    requestAnimationFrame(() => textareaRef.current?.focus());
  }, [actions, chosenProvider]);

  const handleSubmit = useCallback(
    async (e: FormEvent) => {
      e.preventDefault();
      const text = input.trim();
      if (!text || streaming) return;

      // Auto-create a conversation on first send
      let convId = activeConvId;
      if (!convId) {
        const meta = await actions.newConversation({
          provider: chosenProvider,
          title: text.slice(0, 24) || "新对话",
        });
        convId = meta.conv_id;
        setOrphanDraft("");
      }

      // /compact intercept — call the dedicated endpoint instead of
      // sending the slash-command as a chat message.
      if (/^\/compact\b/i.test(text)) {
        useConversationStore.getState().setInputDraft(convId, "");
        try {
          const r = await actions.runCompact(convId, { provider: chosenProvider });
          console.info("[BOT100] compact:", r.output);
        } catch (err) {
          console.error("[BOT100] compact failed:", err);
        } finally {
          await actions.refreshList();
        }
        return;
      }

      try {
        await actions.sendMessage(convId, text, { provider: chosenProvider });
      } finally {
        await actions.refreshList();
      }
    },
    [actions, activeConvId, chosenProvider, input, streaming],
  );

  const handleStopOrStopAndNew = useCallback(async () => {
    if (!activeConvId || !streaming) return;
    const draft = input.trim();
    if (draft) {
      // Stop & New: abort current stream, then send the new message
      await actions.stopAndSend(activeConvId, draft, { provider: chosenProvider });
      await actions.refreshList();
    } else {
      // Plain abort
      await actions.abortActive(activeConvId);
    }
  }, [actions, activeConvId, chosenProvider, input, streaming]);

  const handleSlashPick = useCallback(
    (entry: SlashEntry) => {
      if (entry.kind === "ui") {
        if (entry.command === "/clear") {
          void handleNewSession();
        }
        return;
      }
      const next = `${entry.command} `;
      if (activeConvId) {
        useConversationStore.getState().setInputDraft(activeConvId, next);
      } else {
        setOrphanDraft(next);
      }
      setSlashIdx(0);
      requestAnimationFrame(() => textareaRef.current?.focus());
    },
    [activeConvId, handleNewSession],
  );

  // ── Early exits ─────────────────────────────────────────────────────
  if (healthError) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-center p-8 gap-3">
        <ServerCrash className="w-10 h-10 text-red-500" aria-hidden />
        <h2 className="font-headline text-2xl italic font-medium text-[#31332c]">
          BOT100 chat server unreachable
        </h2>
        <p className="font-body text-sm text-[#565e71] opacity-80 max-w-md">
          Tried <code className="font-mono">{api.baseUrl}</code> — {healthError}
        </p>
        <p className="font-mono text-xs text-[#8c8f85] mt-4 px-4 py-3 rounded-lg bg-white/40">
          cd backend/bot100 &amp;&amp; python -m server.chat_server
        </p>
      </div>
    );
  }
  if (!health) {
    return (
      <div className="flex items-center justify-center h-full">
        <Loader2 className="w-6 h-6 animate-spin text-[#565e71]" aria-hidden />
      </div>
    );
  }

  // ── Render ──────────────────────────────────────────────────────────
  return (
    <div className="flex h-full w-full">
      <SessionSidebar
        onNew={handleNewSession}
        onPick={(cid) => actions.switchTo(cid)}
        onRename={async (cid, title) => {
          await actions.renameConversation(cid, title);
          await actions.refreshList();
        }}
        onDelete={async (cid) => {
          await actions.deleteConversation(cid);
        }}
      />

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="px-8 pt-6 pb-3 border-b border-[#b1b3a9]/15 bg-white/40 backdrop-blur-md">
          <div className="flex items-center justify-between gap-4 mb-2">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-9 h-9 rounded-full bg-[#565e71]/10 flex items-center justify-center shrink-0">
                <Bot className="w-5 h-5 text-[#565e71]" aria-hidden />
              </div>
              <div className="min-w-0">
                <h1 className="font-headline text-2xl italic font-medium text-[#31332c] leading-tight truncate">
                  {activeConv?.meta.title || "BOT100"}
                </h1>
                <p className="text-[10px] uppercase tracking-widest font-label text-[#8c8f85]">
                  医药政策研究自主代理 · {health.tool_count} tools · {health.provider_count} providers
                  {activeConvId && ` · #${activeConvId.slice(0, 6)}`}
                </p>
              </div>
            </div>
            <ProviderSelector
              providers={providers}
              value={chosenProvider}
              onChange={setChosenProvider}
              disabled={streaming}
            />
          </div>
        </header>

        <div
          ref={scrollRef}
          className="flex-1 overflow-y-auto custom-scrollbar px-8 py-6 space-y-6"
        >
          {turns.length === 0 && (
            <EmptyState tools={tools} provider={chosenProvider} hasActive={Boolean(activeConvId)} />
          )}
          {turns.map((t) => (
            <TurnRow
              key={`${t.id}:${editingTurnId === t.id ? `edit:${t.text}` : "view"}`}
              turn={t}
              streaming={streaming}
              isEditing={editingTurnId === t.id}
              canRewind={typeof t.keepCount === "number" && Boolean(activeConvId)}
              onStartEdit={() => setEditingTurnId(t.id)}
              onCancelEdit={() => setEditingTurnId(null)}
              onSubmitEdit={async (newText: string) => {
                if (!activeConvId) return;
                setEditingTurnId(null);
                try {
                  await actions.editAndResend(activeConvId, t, newText, {
                    provider: chosenProvider,
                  });
                } catch (err) {
                  console.error("[BOT100] editAndResend failed:", err);
                } finally {
                  await actions.refreshList();
                }
              }}
              onRegenerate={async () => {
                if (!activeConvId) return;
                try {
                  await actions.regenerateFrom(activeConvId, t, {
                    provider: chosenProvider,
                  });
                } catch (err) {
                  console.error("[BOT100] regenerateFrom failed:", err);
                } finally {
                  await actions.refreshList();
                }
              }}
            />
          ))}
        </div>

        <form
          onSubmit={handleSubmit}
          className="px-8 py-4 border-t border-[#b1b3a9]/15 bg-white/40 backdrop-blur-md"
        >
          <div className="relative flex items-end gap-1.5 rounded-2xl bg-white/80 border border-[#b1b3a9]/30 p-2 focus-within:ring-2 focus-within:ring-[#565e71]/30 transition-shadow">
            {slashOpen && slashEntries.length > 0 && (
              <SlashCommandMenu
                entries={slashEntries}
                highlightIndex={slashIdx}
                onPick={handleSlashPick}
                onHover={setSlashIdx}
              />
            )}
            {/* Token ring on the leftmost — always visible, animates as input changes */}
            <TokenRingChart
              estimate={tokenEstimate}
              size={34}
              onClick={() => {
                if (!activeConvId) return;
                if (tokenEstimate && tokenEstimate.percent >= 80) {
                  useConversationStore.getState().setInputDraft(activeConvId, "/compact ");
                  requestAnimationFrame(() => textareaRef.current?.focus());
                }
              }}
            />
            <div className="flex-1 min-w-0 flex flex-col">
              {/* File chips render above textarea when files are pending */}
              {activeConvId && (
                <div className="flex items-center gap-1 -ml-1">
                  {/* paperclip + chips both rendered by FileUploader */}
                </div>
              )}
              <textarea
                ref={textareaRef}
                value={input}
                onChange={(e) => {
                  const v = e.target.value;
                  if (activeConvId) {
                    useConversationStore.getState().setInputDraft(activeConvId, v);
                  } else {
                    setOrphanDraft(v);
                  }
                }}
                onKeyDown={(e) => {
                  if (e.nativeEvent.isComposing || e.key === "Process") return;
                  if (slashOpen && slashEntries.length > 0) {
                    if (e.key === "ArrowDown") {
                      e.preventDefault();
                      setSlashIdx((i) => (i + 1) % slashEntries.length);
                      return;
                    }
                    if (e.key === "ArrowUp") {
                      e.preventDefault();
                      setSlashIdx((i) =>
                        (i - 1 + slashEntries.length) % slashEntries.length,
                      );
                      return;
                    }
                    if (e.key === "Enter" || e.key === "Tab") {
                      if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                        // fall through to submit
                      } else {
                        e.preventDefault();
                        const picked = slashEntries[slashIdx];
                        if (picked) handleSlashPick(picked);
                        return;
                      }
                    }
                    if (e.key === "Escape") {
                      e.preventDefault();
                      if (activeConvId) {
                        useConversationStore.getState().setInputDraft(activeConvId, "");
                      } else {
                        setOrphanDraft("");
                      }
                      return;
                    }
                  }
                  if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                    e.preventDefault();
                    void handleSubmit(e as unknown as FormEvent);
                  }
                }}
                placeholder={
                  activeConvId
                    ? "继续这个对话…  /compact 压缩上下文 · / 调专家"
                    : "开始新对话(发送即创建)  · 或在左侧选择历史会话"
                }
                rows={2}
                className="flex-1 resize-none bg-transparent px-3 py-1.5 text-sm font-body focus:outline-none disabled:opacity-50"
              />
            </div>
            {activeConv && (
              <FileUploader
                files={activeConv.meta.files}
                pendingIds={activeConv.pendingFileIds}
                uploading={false}
                onUpload={async (file) => {
                  await actions.uploadFile(activeConv.meta.conv_id, file);
                }}
                onRemove={async (fid) => {
                  await actions.removeFile(activeConv.meta.conv_id, fid);
                }}
                disabled={streaming}
              />
            )}
            {streaming ? (
              <button
                type="button"
                onClick={handleStopOrStopAndNew}
                className={`px-4 py-2 rounded-xl text-white text-sm font-medium flex items-center gap-1.5 ${
                  input.trim()
                    ? "bg-orange-500 hover:bg-orange-600"
                    : "bg-red-500/90 hover:bg-red-600"
                }`}
                title={input.trim() ? "中断当前回答并发送新消息" : "中断当前回答"}
              >
                <Square className="w-3.5 h-3.5" aria-hidden />
                {input.trim() ? "Stop & Send" : "Stop"}
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim()}
                className="px-4 py-2 rounded-xl bg-[#565e71] hover:bg-[#31332c] text-white text-sm font-medium flex items-center gap-1.5 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <Send className="w-3.5 h-3.5" aria-hidden />
                Send
              </button>
            )}
          </div>
          <div className="flex items-center justify-between mt-2 px-2">
            <p className="text-[10px] tracking-wider uppercase font-label text-[#8c8f85]">
              ⌘+Enter 发送 · 流式中再发即中断重发 · 沙盒：
              <code className="font-mono">{health.bot100_home.split("/").pop()}</code>
              {tokenEstimate && tokenEstimate.percent >= 80 && (
                <span className="ml-2 text-orange-600">
                  · 上下文已用 {tokenEstimate.percent.toFixed(0)}% — 建议 /compact
                </span>
              )}
            </p>
            <p className="text-[10px] tracking-wider font-mono text-[#8c8f85]">
              {streaming ? "streaming…" : activeConvId ? "ready" : "no session"}
            </p>
          </div>
        </form>
      </div>

      {/* Right rail — tool inventory + system-prompt inspector trigger */}
      <aside className="hidden xl:flex flex-col w-72 border-l border-[#b1b3a9]/15 bg-white/30 backdrop-blur-md">
        <header className="px-5 pt-6 pb-3 border-b border-[#b1b3a9]/15 flex items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <Wrench className="w-4 h-4 text-[#565e71]" aria-hidden />
              <h2 className="font-headline text-base italic font-medium text-[#31332c]">
                Available Tools
              </h2>
            </div>
            <p className="text-[10px] uppercase tracking-widest font-label text-[#8c8f85]">
              {tools.length} registered · auto/notify/approve
            </p>
          </div>
          <button
            type="button"
            onClick={() => setInspectorOpen(true)}
            className="p-1.5 rounded-md text-[#565e71] hover:bg-black/5"
            title="查看注入到 LLM 的分层 system prompt"
            aria-label="查看 system prompt"
          >
            <Layers className="w-4 h-4" aria-hidden />
          </button>
        </header>
        <ul className="flex-1 overflow-y-auto custom-scrollbar px-3 py-3 space-y-1.5">
          {tools.map((t) => (
            <li
              key={t.name}
              className="px-3 py-2 rounded-lg hover:bg-white/60 transition-colors"
              title={t.description}
            >
              <div className="flex items-center justify-between gap-2">
                <code className="font-mono text-[12px] text-[#31332c] truncate">{t.name}</code>
                <span
                  className={`text-[9px] uppercase tracking-wider font-label px-1.5 py-0.5 rounded ${
                    t.permission === "auto"
                      ? "bg-emerald-100 text-emerald-700"
                      : t.permission === "notify"
                      ? "bg-blue-100 text-blue-700"
                      : "bg-amber-100 text-amber-700"
                  }`}
                >
                  {t.permission}
                </span>
              </div>
              <p className="text-[10.5px] text-[#565e71] opacity-75 line-clamp-2 mt-0.5 leading-relaxed">
                {t.description}
              </p>
            </li>
          ))}
        </ul>
      </aside>

      <SystemPromptInspector
        api={api}
        experts={experts}
        open={inspectorOpen}
        onClose={() => setInspectorOpen(false)}
        convId={activeConvId}
      />
    </div>
  );
}

// ── Sub-components ────────────────────────────────────────────────────

function EmptyState({
  tools,
  provider,
  hasActive,
}: {
  tools: ToolInfo[];
  provider: string | null;
  hasActive: boolean;
}) {
  const samples = [
    "对北京、上海、广州 2024 年集采政策做对比分析",
    "爬取最新医保目录调整文件，提取价格变动条目",
    "用刚才那批 ITS 数据生成中断时间序列回归报告",
  ];
  return (
    <div className="max-w-2xl mx-auto pt-12">
      <div className="text-center mb-8">
        <Sparkles className="w-8 h-8 mx-auto text-[#565e71] mb-3" aria-hidden />
        <h2 className="font-headline text-3xl italic font-medium text-[#31332c]">
          {hasActive ? "在这里继续对话." : "Ready to research."}
        </h2>
        <p className="font-body text-sm text-[#565e71] opacity-80 mt-2">
          {provider
            ? `Active model: ${provider}. ${tools.length} tools available.`
            : "Pick a model in the top-right, then describe a research question."}
        </p>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {samples.map((s) => (
          <div
            key={s}
            className="px-4 py-3 rounded-xl bg-white/50 border border-[#b1b3a9]/20 text-[13px] text-[#31332c] hover:bg-white/80 transition-colors cursor-default"
          >
            {s}
          </div>
        ))}
      </div>
    </div>
  );
}

interface TurnRowProps {
  turn: ChatTurn;
  streaming?: boolean;
  isEditing?: boolean;
  canRewind?: boolean;
  onStartEdit?: () => void;
  onCancelEdit?: () => void;
  onSubmitEdit?: (newText: string) => void | Promise<void>;
  onRegenerate?: () => void | Promise<void>;
}

function TurnRow({
  turn,
  streaming = false,
  isEditing = false,
  canRewind = false,
  onStartEdit,
  onCancelEdit,
  onSubmitEdit,
  onRegenerate,
}: TurnRowProps) {
  const isUser = turn.role === "user";
  const routeSource =
    turn.routedExpert?.source === "intent_router" ? "Auto-routed" : "Routed";

  const [editDraft, setEditDraft] = useState(turn.text);

  const submitEdit = useCallback(() => {
    const next = editDraft.trim();
    if (!next || !onSubmitEdit) return;
    void onSubmitEdit(next);
  }, [editDraft, onSubmitEdit]);

  const showEditButton =
    isUser && canRewind && !streaming && !turn.isStreaming && !isEditing;
  const showRegenerateButton =
    !isUser && canRewind && !streaming && !turn.isStreaming;

  return (
    <div
      className={`group flex ${isUser ? "justify-end" : "justify-start"} relative`}
    >
      <div
        className={`max-w-[85%] px-5 py-3 rounded-2xl ${
          isUser
            ? "bg-[#dbe2f9]/60 text-[#31332c]"
            : "bg-white/70 text-[#31332c] border border-[#b1b3a9]/15"
        }`}
      >
        {!isUser && turn.routedExpert && (
          <div className="mb-2 px-3 py-1.5 rounded-lg bg-amber-50 border border-amber-200 text-[11px] text-amber-800 flex items-start gap-2">
            <Sparkles className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden />
            <div>
              {routeSource} to{" "}
              <code className="font-mono font-medium">{turn.routedExpert.expertId}</code>{" "}
              expert
              {turn.routedExpert.requiresPreCreate && (
                <span className="ml-1.5 text-[9px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-amber-200/70">
                  pre-create
                </span>
              )}
              <p className="text-[10.5px] opacity-80 mt-0.5">
                {turn.routedExpert.description}
              </p>
            </div>
          </div>
        )}
        {!isUser && turn.thinking && (
          <details className="mb-2">
            <summary className="text-[10px] uppercase tracking-wider font-label text-[#8c8f85] cursor-pointer hover:text-[#565e71]">
              thinking ({turn.thinking.length} chars)
            </summary>
            <pre className="text-[11px] font-mono opacity-70 whitespace-pre-wrap mt-1 max-h-48 overflow-y-auto">
              {turn.thinking}
            </pre>
          </details>
        )}
        {isEditing && isUser ? (
          <div className="flex flex-col gap-2 min-w-[18rem]">
            <textarea
              value={editDraft}
              onChange={(e) => setEditDraft(e.target.value)}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                  e.preventDefault();
                  submitEdit();
                } else if (e.key === "Escape") {
                  e.preventDefault();
                  onCancelEdit?.();
                }
              }}
              className="font-body text-[14px] leading-relaxed bg-white/80 border border-[#b1b3a9]/40 rounded-lg p-2 resize-y focus:outline-none focus:ring-2 focus:ring-[#565e71]/30"
              rows={Math.min(10, Math.max(2, editDraft.split("\n").length))}
              autoFocus
            />
            <div className="flex justify-end gap-2 text-[11px]">
              <button
                type="button"
                onClick={() => onCancelEdit?.()}
                className="px-2 py-1 rounded-md bg-white/60 hover:bg-white text-[#565e71] flex items-center gap-1"
              >
                <X className="w-3 h-3" aria-hidden /> 取消
              </button>
              <button
                type="button"
                onClick={submitEdit}
                disabled={!editDraft.trim()}
                className="px-2 py-1 rounded-md bg-[#565e71] text-white hover:bg-[#31332c] disabled:opacity-40 flex items-center gap-1"
              >
                <Check className="w-3 h-3" aria-hidden /> 保存并重新生成
              </button>
            </div>
            <p className="text-[10px] text-[#8c8f85]">⌘/Ctrl + Enter 提交 · Esc 取消</p>
          </div>
        ) : (
          turn.text &&
          (isUser ? (
            <div className="font-body text-[14px] leading-relaxed whitespace-pre-wrap">
              {turn.text}
            </div>
          ) : (
            <MessageMarkdown source={turn.text} streaming={turn.isStreaming} />
          ))
        )}
        {turn.toolCalls.map((tc) => (
          <ToolCallCard
            key={tc.id}
            name={tc.name}
            input={tc.input}
            result={tc.result}
            durationMs={
              tc.endedAt && tc.startedAt ? tc.endedAt - tc.startedAt : undefined
            }
          />
        ))}
        {!turn.text && !turn.toolCalls.length && turn.isStreaming && (
          <div className="flex items-center gap-2 text-[12px] font-mono text-[#8c8f85]">
            <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden />
            thinking…
          </div>
        )}
        {turn.errorMessage && (
          <div className="mt-2 px-3 py-2 rounded-lg bg-red-50 border border-red-200 text-[12px] text-red-700">
            {turn.errorMessage}
          </div>
        )}
      </div>
      {(showEditButton || showRegenerateButton) && (
        <div
          className={`absolute -bottom-2 ${
            isUser ? "right-2" : "left-2"
          } flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity`}
        >
          {showEditButton && (
            <button
              type="button"
              onClick={() => onStartEdit?.()}
              title="编辑这条消息并重新生成"
              className="px-2 py-0.5 rounded-md bg-white shadow-sm border border-[#b1b3a9]/30 text-[10px] text-[#565e71] hover:text-[#31332c] hover:bg-white flex items-center gap-1"
            >
              <Pencil className="w-3 h-3" aria-hidden /> 编辑
            </button>
          )}
          {showRegenerateButton && (
            <button
              type="button"
              onClick={() => onRegenerate?.()}
              title="从这一回复处回滚并重新生成"
              className="px-2 py-0.5 rounded-md bg-white shadow-sm border border-[#b1b3a9]/30 text-[10px] text-[#565e71] hover:text-[#31332c] hover:bg-white flex items-center gap-1"
            >
              <RotateCcw className="w-3 h-3" aria-hidden /> 重新生成
            </button>
          )}
        </div>
      )}
    </div>
  );
}
