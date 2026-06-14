/**
 * ChatPanel — right-side drawer for the graph-editing agent.
 *
 * Phase A scope: chat-only. Renders user messages, streamed assistant
 * text, thinking shimmer, and tool-call cards. NO graph integration —
 * tool side-effects are read-only against the active scene.
 *
 * State management is local (useState) because Phase A doesn't need
 * cross-component coordination; Phase B will lift to Zustand when the
 * canvas needs to react to draft entity events.
 *
 * The panel binds 1:1 to the active scene. Switching scenes
 * automatically swaps to (or creates) that scene's session.
 */

import {
  type ClipboardEvent,
  type FormEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  FileText,
  MessageSquare,
  MessageSquarePlus,
  Paperclip,
  Pin,
  Plus,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { useStore } from "zustand";
import { useDeleteConfirm } from "../components/deleteConfirmContext";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { migrateReplacementPositions } from "../canvas/layout";
import {
  type AttachmentRead,
  type SceneMemoryRead,
  commitAgentDrafts,
  createAgentSession,
  createSceneMemory,
  deleteAttachment,
  deleteSceneMemory,
  discardAgentDrafts,
  getAgentDraftItems,
  getAgentSession,
  listAgentModels,
  listAgentSessions,
  listSceneMemory,
  patchAgentSessionTitle,
  resumeAgentTurn,
  sendAgentTurn,
  sendCodexExtraction,
  uploadAttachment,
} from "./api";
import { formatAgentChangeSummary, formatCodexPhase } from "./formatters";
import { deriveSessionTitleFromMessages, isPlaceholderSessionTitle } from "./sessionTitle";
import { MarkdownRenderer } from "./MarkdownRenderer";
import {
  composeTurnText,
  isRecoverableAssistantMessage,
  selectVisibleToolCalls,
} from "./turnHelpers";
import type {
  AgentDraftEvent,
  AgentMessageRead,
  AgentModelOption,
  AgentSessionRead,
  AgentTurnEvent,
  ContentBlock,
} from "./types";

// localStorage key for persisting the user's model choice across reloads.
// Keyed by user (single-tenant app), not session — switching scenes/sessions
// keeps the same model unless the user picks a different one.
const MODEL_STORAGE_KEY = "bot050.agent.model";

interface ModelChoice {
  provider: string;
  model: string;
}

function readStoredModelChoice(): ModelChoice | null {
  try {
    const raw = localStorage.getItem(MODEL_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as ModelChoice;
    if (parsed && typeof parsed.provider === "string" && typeof parsed.model === "string") {
      return parsed;
    }
  } catch {
    // Corrupt entry — drop it.
  }
  return null;
}

function writeStoredModelChoice(choice: ModelChoice | null): void {
  try {
    if (choice) {
      localStorage.setItem(MODEL_STORAGE_KEY, JSON.stringify(choice));
    } else {
      localStorage.removeItem(MODEL_STORAGE_KEY);
    }
  } catch {
    // Storage quota or privacy mode — not load-bearing.
  }
}

const DRAFT_EVENT_TYPES = new Set<AgentDraftEvent["type"]>([
  "draft_entity_added",
  "draft_entity_updated",
  "draft_entity_deleted",
  "draft_relation_added",
  "draft_relation_updated",
  "draft_relation_deleted",
  "draft_group_added",
  "draft_group_updated",
  "draft_group_deleted",
  "draft_issue_added",
  "draft_issue_updated",
  "draft_solution_added",
  "draft_solution_updated",
  "draft_solution_deleted",
]);

function isDraftEvent(event: AgentTurnEvent): event is AgentDraftEvent {
  return DRAFT_EVENT_TYPES.has(event.type as AgentDraftEvent["type"]);
}

// In-flight assistant turn — built from streamed events, flushed to
// `messages` when the turn completes.
interface InFlight {
  text: string;
  thinking: string;
  toolCalls: Array<{
    toolUseId: string;
    toolName: string;
    input: Record<string, unknown>;
    result?: unknown;
    error?: string;
  }>;
  /** Codex extraction phase log — every `phase` SSE event appended in
   * order. Rendered as a step list above the thinking trail so progress
   * stays visible alongside (rather than mixed into) the model's
   * reasoning text. Empty for non-Codex turns. */
  phaseLog: Array<{ phase: string; progress: number }>;
}

const EMPTY_INFLIGHT: InFlight = {
  text: "",
  thinking: "",
  toolCalls: [],
  phaseLog: [],
};

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

// Cap the live tool-call list so a fan-out turn (10+ calls) doesn't push
// the user's prompt and the streaming answer out of view. We keep only
// the latest `max` entries; older ones are summarized as a single
// collapsible chip.
const TOOL_CALL_WINDOW_MAX = 3;

export function ChatPanel() {
  const store = usePolicyGraphStore();
  const { requestDeleteConfirm } = useDeleteConfirm();
  const activeSceneId = useStore(store, (s) => s.activeSceneId);
  const draftEntityIds = useStore(store, (s) => s.draftEntityIds);
  const draftRelationIds = useStore(store, (s) => s.draftRelationIds);
  const draftGroupIds = useStore(store, (s) => s.draftGroupIds);
  const draftIssueIds = useStore(store, (s) => s.draftIssueIds);
  const draftSolutionIds = useStore(store, (s) => s.draftSolutionIds);
  const tombstonedEntityIds = useStore(store, (s) => s.tombstonedEntityIds);
  const tombstonedRelationIds = useStore(store, (s) => s.tombstonedRelationIds);
  const tombstonedGroupIds = useStore(store, (s) => s.tombstonedGroupIds);
  const tombstonedIssueIds = useStore(store, (s) => s.tombstonedIssueIds);
  const tombstonedSolutionIds = useStore(store, (s) => s.tombstonedSolutionIds);
  // Issue + solution drafts are counted alongside entity/relation/group
  // drafts so the sandbox bar surfaces every change the agent staged —
  // before this fix upsert_solution / upsert_issue silently created drafts
  // the user couldn't see or commit.
  const draftCount =
    draftEntityIds.size +
    draftRelationIds.size +
    draftGroupIds.size +
    draftIssueIds.size +
    draftSolutionIds.size +
    tombstonedEntityIds.size +
    tombstonedRelationIds.size +
    tombstonedGroupIds.size +
    tombstonedIssueIds.size +
    tombstonedSolutionIds.size;
  const [open, setOpen] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<AgentMessageRead[]>([]);
  const [draft, setDraft] = useState("");
  const [inFlight, setInFlight] = useState<InFlight>(EMPTY_INFLIGHT);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sandboxBusy, setSandboxBusy] = useState<"commit" | "discard" | null>(null);
  const [sandboxToast, setSandboxToast] = useState<string | null>(null);
  // Phase C Slice C — pending file attachments. Upload writes the file
  // to disk + db immediately, but the agent doesn't see it until the
  // user sends a turn (decision: pending queue, not auto-trigger). On
  // submit we stitch a `[已附加文件: ...]` hint onto the prompt so the
  // agent knows to call read_attachment with these specific ids.
  const [pendingAttachments, setPendingAttachments] = useState<AttachmentRead[]>([]);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  // Phase C Slice C.5 — per-scene rules. Refetched on scene swap and
  // after every agent turn (the agent can call remember_rule /
  // forget_rule mid-turn so we can't trust local state).
  const [sceneRules, setSceneRules] = useState<SceneMemoryRead[]>([]);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [rulesAddText, setRulesAddText] = useState("");
  const [addingRule, setAddingRule] = useState(false);
  const [creatingSession, setCreatingSession] = useState(false);
  // Session-history dropdown state (Slice X — history reload). The list
  // is repopulated whenever the scene changes or a new session is created.
  const [sessions, setSessions] = useState<AgentSessionRead[]>([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyFilter, setHistoryFilter] = useState("");
  const [switchingSession, setSwitchingSession] = useState(false);
  // Slice G.1 — context-window indicator. Refreshed on bind + after
  // every 'done' SSE event so the user sees usage tick up live.
  // `inputTokens` is the LAST turn's input size (the current context
  // size). `window` is the model's context cap (1M for GLM-5.1). The
  // threshold is the soft warning line (81.5% of the window).
  const [sessionUsage, setSessionUsage] = useState<{
    inputTokens: number;
    window: number;
    threshold: number;
  } | null>(null);
  // Slice G.2 — transient notice shown during/after auto-compact.
  const [compactNotice, setCompactNotice] = useState<string | null>(null);
  // Migration 0032 dedup pipeline — surfaces matched-existing or
  // rejected-grounding feedback. `tone` drives the colour (info for
  // dedup hits, warning for grounding rejection). The bubble is purely
  // transient — clears on next turn / user interaction.
  const [dedupNotice, setDedupNotice] = useState<{
    text: string;
    tone: "info" | "warning";
  } | null>(null);
  // Model picker (Phase D). Catalog comes from /api/agent/models on
  // mount; the user's choice persists in localStorage across reloads.
  // `selectedKey` is `<provider>:<model>` so the <select> can use a
  // single string. When null, the backend's deployment default applies.
  const [modelOptions, setModelOptions] = useState<AgentModelOption[]>([]);
  const [selectedModelKey, setSelectedModelKey] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  // Tracks the active turn's promise so a barge-in submission can
  // `await` it after `abort()`. Without this, the old turn's finally
  // block could clobber state set by the new turn (R3 barge-in).
  const pendingTurnRef = useRef<Promise<void> | null>(null);
  // Monotonic stamp identifying which submit() invocation owns the
  // streaming state. Each submit bumps this immediately on entry, so
  // a concurrent older submit's finally sees the bump and skips its
  // cleanup — preventing a streaming=false flicker between turns.
  const turnStampRef = useRef(0);
  // R4: turns can outlive a scene switch. Each in-flight SSE registers
  // here keyed by sessionId; the scene-swap effect reads the map to
  // decide whether the new scene has a still-running background turn,
  // and the wrapped onEvent uses the captured sessionId to drop UI
  // updates whose target scene the user has navigated away from.
  const activeTurnsRef = useRef(
    new Map<
      string,
      { ac: AbortController; promise: Promise<void>; stamp: number }
    >(),
  );
  // Live mirror of `sessionId` state — the wrapped onEvent reads this
  // every event (synchronously) to decide whether the active scene
  // still wants this stream's UI updates. A ref avoids re-binding the
  // wrapper across renders.
  const activeSessionRef = useRef<string | null>(null);

  // Auto-scroll to bottom when messages or in-flight text changes.
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, inFlight]);

  // Mirror sessionId into a ref so the (turn-scoped) onEvent wrapper
  // can synchronously check it on every event without re-binding.
  useEffect(() => {
    activeSessionRef.current = sessionId;
  }, [sessionId]);

  // Load model catalog once on mount. Pick the user's stored choice if
  // it's still valid + enabled; otherwise fall back to the backend's
  // is_default option, otherwise the first non-disabled row.
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const res = await listAgentModels();
        if (cancelled) return;
        setModelOptions(res.options);
        const stored = readStoredModelChoice();
        const storedRow = stored
          ? res.options.find(
              (o) =>
                o.provider === stored.provider &&
                o.model === stored.model &&
                !o.disabled,
            )
          : null;
        if (storedRow) {
          setSelectedModelKey(`${storedRow.provider}:${storedRow.model}`);
          return;
        }
        const def =
          res.options.find((o) => o.is_default && !o.disabled) ??
          res.options.find((o) => !o.disabled) ??
          null;
        if (def) {
          setSelectedModelKey(`${def.provider}:${def.model}`);
        }
      } catch {
        // Catalog endpoint missing or down — fall back to backend default
        // (no override sent on turns).
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const selectedModel = useMemo(() => {
    if (!selectedModelKey) return null;
    const [provider, model] = selectedModelKey.split(":");
    return modelOptions.find(
      (o) => o.provider === provider && o.model === model,
    ) ?? null;
  }, [selectedModelKey, modelOptions]);

  const latestRecoverableMessage = useMemo(() => {
    const last = messages.length > 0 ? messages[messages.length - 1] : null;
    return last && isRecoverableAssistantMessage(last) ? last : null;
  }, [messages]);

  const refreshSessionSnapshot = useCallback(async (targetSessionId: string) => {
    const detail = await getAgentSession(targetSessionId);
    if (targetSessionId !== activeSessionRef.current) return;
    setMessages(detail.messages);
    setSessionUsage({
      inputTokens: detail.session.last_turn_input_tokens,
      window: detail.session.context_window_tokens,
      threshold: detail.session.compact_threshold_tokens,
    });
  }, []);

  const handleModelChange = useCallback(
    (key: string) => {
      setSelectedModelKey(key);
      const [provider, model] = key.split(":");
      const row = modelOptions.find(
        (o) => o.provider === provider && o.model === model,
      );
      if (row && !row.disabled) {
        writeStoredModelChoice({ provider: row.provider, model: row.model });
      }
    },
    [modelOptions],
  );

  // New-session button: spin up a fresh agent_sessions row for the
  // active scene and bind the panel to it. Old session's drafts stay
  // attached to the old session on disk (the user can re-open it from
  // listAgentSessions to find them); the canvas overlay flips to the
  // new session via setAgentDraftSession, which clears the local
  // draftIds bookkeeping. Confirm before nuking visible drafts.
  const handleNewSession = useCallback(async () => {
    if (!activeSceneId || creatingSession) return;
    if (draftCount > 0) {
      const ok = window.confirm(
        `当前会话还有 ${draftCount} 项未提交草稿。新开会话会清空画布上的虚线覆盖（草稿仍保留在原会话里），确认?`,
      );
      if (!ok) return;
    }
    setCreatingSession(true);
    setError(null);
    try {
      const fresh = await createAgentSession(activeSceneId, "新会话");
      const detail = await getAgentSession(fresh.id);
      setSessionId(fresh.id);
      setMessages(detail.messages);
      setInFlight(EMPTY_INFLIGHT);
      setSessionUsage({
        inputTokens: detail.session.last_turn_input_tokens,
        window: detail.session.context_window_tokens,
        threshold: detail.session.compact_threshold_tokens,
      });
      store.getState().setAgentDraftSession(fresh.id);
      // Prepend to the history list so it shows up at the top of the
      // dropdown immediately — the next listAgentSessions on scene swap
      // will return the same ordering.
      setSessions((prev) => [fresh, ...prev.filter((s) => s.id !== fresh.id)]);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "新会话创建失败");
    } finally {
      setCreatingSession(false);
    }
  }, [activeSceneId, creatingSession, draftCount, store]);

  // Manual session switch from the history dropdown. Skips the abort/
  // turn-tracking gymnastics in the scene-bind effect because we're not
  // changing scenes — drafts owned by the OLD session stay attached on
  // disk; the canvas overlay swaps to the target session below.
  const handleSelectSession = useCallback(
    async (targetId: string) => {
      if (!activeSceneId || switchingSession || streaming) return;
      if (targetId === sessionId) {
        setHistoryOpen(false);
        return;
      }
      setSwitchingSession(true);
      setError(null);
      try {
        const detail = await getAgentSession(targetId);
        setSessionId(targetId);
        setMessages(detail.messages);
        setInFlight(EMPTY_INFLIGHT);
        setSessionUsage({
          inputTokens: detail.session.last_turn_input_tokens,
          window: detail.session.context_window_tokens,
          threshold: detail.session.compact_threshold_tokens,
        });
        store.getState().setAgentDraftSession(targetId);
        // Restore abort handle if a background turn is running for the
        // target session (mirror of the scene-bind effect's R4 logic).
        const existing = activeTurnsRef.current.get(targetId);
        if (existing) {
          abortRef.current = existing.ac;
          pendingTurnRef.current = existing.promise;
          setStreaming(true);
        } else {
          abortRef.current = null;
          pendingTurnRef.current = null;
          setStreaming(false);
        }
        setHistoryOpen(false);
        setHistoryFilter("");
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "切换会话失败");
      } finally {
        setSwitchingSession(false);
      }
    },
    [activeSceneId, sessionId, store, streaming, switchingSession],
  );

  // When the scene changes, swap to that scene's session (or create one).
  // Also tells the store which session owns the canvas's draft overlay.
  useEffect(() => {
    let cancelled = false;
    // R4: do NOT abort the previous scene's stream. The agent might
    // still be reasoning / writing drafts; killing it loses partial
    // work and aborts the user's task. The wrapped onEvent in submit()
    // filters UI events by session so the old stream can't pollute
    // the new scene's panel; the store's draft-event filter handles
    // the canvas isolation. Local UI state (inFlight, messages) is
    // reset for the new scene below.
    setInFlight(EMPTY_INFLIGHT);
    setHistoryOpen(false);
    setHistoryFilter("");
    if (!activeSceneId) {
      setSessionId(null);
      setMessages([]);
      setSessions([]);
      setStreaming(false);
      abortRef.current = null;
      pendingTurnRef.current = null;
      store.getState().setAgentDraftSession(null);
      return;
    }
    void (async () => {
      try {
        const fresh = await listAgentSessions(activeSceneId);
        if (cancelled) return;
        // Backend returns DESC by created_at, so [0] is the newest.
        const target =
          fresh[0] ??
          (await createAgentSession(activeSceneId, "默认会话"));
        // If we just had to create the auto-default, refetch so the list
        // reflects it without an extra round-trip.
        const sessionsForState = fresh.length > 0 ? fresh : [target];
        setSessions(sessionsForState);
        if (cancelled) return;
        const detail = await getAgentSession(target.id);
        if (cancelled) return;
        setSessionId(target.id);
        setMessages(detail.messages);
        setInFlight(EMPTY_INFLIGHT);
        setError(null);
        setSessionUsage({
          inputTokens: detail.session.last_turn_input_tokens,
          window: detail.session.context_window_tokens,
          threshold: detail.session.compact_threshold_tokens,
        });
        // R4: if the scene we just navigated to has a still-running
        // background turn (started before the user switched away),
        // restore its abort handle and the streaming flag so the
        // cancel button works and the live bubble resumes populating
        // from this point. Earlier deltas are gone (we reset inFlight
        // above); the canonical full reply lands in DB on done.
        const existing = activeTurnsRef.current.get(target.id);
        if (existing) {
          abortRef.current = existing.ac;
          pendingTurnRef.current = existing.promise;
          setStreaming(true);
        } else {
          abortRef.current = null;
          pendingTurnRef.current = null;
          setStreaming(false);
        }
        // Bind the canvas's draft overlay to this session, then replay
        // any drafts persisted on disk so a page refresh mid-edit keeps
        // the dashed nodes/edges visible (see useEffect on sessionId
        // below for the actual hydration call).
        store.getState().setAgentDraftSession(target.id);
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "Failed to load session");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeSceneId, store]);

  function handleEvent(event: AgentTurnEvent) {
    // Draft mutation events (write-tool side effects) flow into the
    // graph store so the canvas re-renders dashed/translucent rows in
    // lockstep with the chat panel's tool-call cards. We branch first
    // so the chat-panel switch below stays focused on conversation UI.
    if (isDraftEvent(event)) {
      store.getState().applyAgentDraftEvent(event);
      return;
    }
    switch (event.type) {
      case "user_message_persisted":
        // Persist the user's bubble immediately so they see their own text.
        setMessages((prev) => [
          ...prev,
          {
            id: event.id,
            session_id: sessionId ?? "",
            role: "user",
            content: event.content,
            ts: new Date().toISOString(),
          },
        ]);
        break;
      case "thinking":
        setInFlight((p) => ({ ...p, thinking: p.thinking + event.text }));
        break;
      case "text":
        setInFlight((p) => ({ ...p, text: p.text + event.text }));
        break;
      case "phase":
        // Codex extraction emits phases in chronological order. Append
        // verbatim — duplicates are intentional (a long stage may emit
        // the same phase twice with progress updates). The renderer
        // collapses consecutive same-phase entries to the latest.
        setInFlight((p) => ({
          ...p,
          phaseLog: [...p.phaseLog, { phase: event.phase, progress: event.progress }],
        }));
        break;
      case "stage_failed":
        // Soft-fail per stage: an extraction stage hit an error but the
        // pipeline kept running. Surface it both as a phase entry (so
        // the progress strip shows the failed step) and as a thinking
        // line (so the user sees WHY before reading the final summary).
        setInFlight((p) => ({
          ...p,
          phaseLog: [
            ...p.phaseLog,
            { phase: `${event.phase}_failed`, progress: 100 },
          ],
          thinking:
            (p.thinking ? p.thinking + "\n" : "") +
            `[stage ${event.stage} failed] ${event.message}`,
        }));
        break;
      case "tool_call_started":
        setInFlight((p) => ({
          ...p,
          toolCalls: [
            ...p.toolCalls,
            {
              toolUseId: event.tool_use_id,
              toolName: event.tool_name,
              input: event.input,
            },
          ],
        }));
        break;
      case "tool_call_completed":
        setInFlight((p) => ({
          ...p,
          toolCalls: p.toolCalls.map((t) =>
            t.toolUseId === event.tool_use_id ? { ...t, result: event.result } : t,
          ),
        }));
        break;
      case "tool_call_failed":
        setInFlight((p) => ({
          ...p,
          toolCalls: p.toolCalls.map((t) =>
            t.toolUseId === event.tool_use_id ? { ...t, error: event.error } : t,
          ),
        }));
        break;
      case "assistant_message_persisted":
        // The backend persisted an assistant message — flush it from
        // in-flight to the canonical messages list, then reset the
        // in-flight buffer for the NEXT iteration of this same turn
        // (model→tool→model loops emit assistant messages multiple
        // times per turn; only the final one is plain text).
        setMessages((prev) => [
          ...prev,
          {
            id: event.id,
            session_id: sessionId ?? "",
            role: "assistant",
            content: event.content,
            ts: new Date().toISOString(),
          },
        ]);
        setInFlight(EMPTY_INFLIGHT);
        break;
      case "error":
        setError(event.message);
        break;
      case "recoverable_error":
        setError(event.message);
        if (sessionId) {
          void refreshSessionSnapshot(sessionId).catch(() => {});
        }
        break;
      case "done":
        setInFlight(EMPTY_INFLIGHT);
        // Agent may have called remember_rule / forget_rule mid-turn —
        // refetch so the rules panel reflects what the system prompt
        // will see on the NEXT turn.
        if (activeSceneId) {
          void listSceneMemory(activeSceneId)
            .then((res) => setSceneRules(res.items))
            .catch(() => {});
        }
        // Slice G.1 — refresh last-turn token usage from the session
        // row so the indicator picks up this turn's input cost.
        if (sessionId) {
          void getAgentSession(sessionId)
            .then(async (d) => {
              setSessionUsage({
                inputTokens: d.session.last_turn_input_tokens,
                window: d.session.context_window_tokens,
                threshold: d.session.compact_threshold_tokens,
              });
              if (!isPlaceholderSessionTitle(d.session.title)) return;
              const nextTitle = deriveSessionTitleFromMessages(d.messages);
              if (!nextTitle) return;
              try {
                const updated = await patchAgentSessionTitle(sessionId, nextTitle);
                setSessions((prev) =>
                  prev.map((s) => (s.id === sessionId ? { ...s, ...updated } : s)),
                );
              } catch {
                // Title auto-rename is best-effort; never block turn completion.
              }
            })
            .catch(() => {});
        }
        break;
      case "draft_issue_matched":
        // Canonical resolver hit — agent's add_issue mapped onto an
        // existing row. Tell the user which issue was reused so they
        // don't think the agent ignored their request.
        setDedupNotice({
          text: `🔁 已合并到现有 issue「${event.label}」（相似度 ${(event.similarity * 100).toFixed(0)}%）`,
          tone: "info",
        });
        setTimeout(() => setDedupNotice(null), 6000);
        break;
      case "draft_solution_matched":
        setDedupNotice({
          text: `🔁 已合并到现有 solution「${event.label}」（相似度 ${(event.similarity * 100).toFixed(0)}%）`,
          tone: "info",
        });
        setTimeout(() => setDedupNotice(null), 6000);
        break;
      case "draft_solution_rejected_grounding":
        // Grounding gate fired — solution semantically distant from the
        // target issue. Warn loudly: this is the "牛头不对马嘴" case the
        // user is most worried about. The agent will retry. Slightly
        // longer linger than the merge notice so users actually catch it.
        setDedupNotice({
          text:
            `⚠️ 方案「${event.solution_label}」与 issue「${event.issue_label}」语义不匹配` +
            (event.score !== null ? ` (cos=${event.score.toFixed(2)})` : "") +
            `，已拦截。Agent 将重试。`,
          tone: "warning",
        });
        setTimeout(() => setDedupNotice(null), 10000);
        break;
      case "compact_started":
        // Slice G.2 — surface a small "compacting..." note. The runner
        // is still streaming summary deltas in the background.
        setCompactNotice(`正在压缩 ${event.messages_to_summarize} 条历史消息…`);
        break;
      case "compact_complete":
        // Reload the full message list so the synthetic summary shows
        // up and the superseded older messages disappear from the UI.
        if (sessionId) {
          void getAgentSession(sessionId)
            .then((d) => {
              setMessages(d.messages);
              setSessionUsage({
                inputTokens: d.session.last_turn_input_tokens,
                window: d.session.context_window_tokens,
                threshold: d.session.compact_threshold_tokens,
              });
            })
            .catch(() => {});
        }
        setCompactNotice(`已压缩 ${event.superseded_count} 条历史消息`);
        // Auto-clear after a few seconds.
        setTimeout(() => setCompactNotice(null), 5000);
        break;
      case "compact_failed":
        setCompactNotice(`压缩失败：${event.error}`);
        setTimeout(() => setCompactNotice(null), 5000);
        break;
      // iteration / max_iterations_reached are silent UX-wise for now.
    }
  }

  /** Convert the current in-flight buffer into an "interrupted" assistant
   * message for the local view. The backend's R2 finally block also
   * persists a partial row to DB; this synthetic row is just for
   * immediate UX feedback during the live session. On page reload, the
   * persisted row from DB takes its place (id matches a real ULID then;
   * the synthetic id below is `local:*` to make that swap obvious). */
  function syntheticInterrupted(snap: InFlight): AgentMessageRead | null {
    const hasText = snap.text.length > 0;
    const hasTools = snap.toolCalls.length > 0;
    if (!hasText && !hasTools) return null;
    const content: ContentBlock[] = [];
    for (const t of snap.toolCalls) {
      content.push({
        type: "tool_use",
        id: t.toolUseId,
        name: t.toolName,
        input: t.input,
      });
    }
    if (hasText) {
      content.push({ type: "text", text: snap.text + "\n\n[已中断]" });
    }
    return {
      id: `local:interrupted:${Date.now()}`,
      session_id: sessionId ?? "",
      role: "assistant",
      content,
      ts: new Date().toISOString(),
    };
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const text = draft.trim();
    const attachmentsForTurn = pendingAttachments;
    // Empty textarea + no attachments → nothing to send. With attachments,
    // an empty prompt becomes the default extraction prompt so the user
    // can drag a transcript in and just hit send.
    if (!text && attachmentsForTurn.length === 0) return;
    if (!sessionId) return;

    // Capture once at submit time. Used for (a) barge-in lookup of
    // an existing turn for THIS session, (b) the onEvent wrapper to
    // filter UI updates if the user navigates away mid-stream.
    const turnSessionId = sessionId;

    // Bump the stamp BEFORE anything else so any concurrent older
    // submit's finally sees the bump and skips its cleanup — keeps
    // `streaming` continuously true across the handoff.
    const myStamp = ++turnStampRef.current;

    // Barge-in: this scene's session already has a running turn.
    // Abort it, flush partial as `[已中断]`, then start the new one.
    // We only barge-in on the SAME session — turns running in OTHER
    // scenes are intentionally left alone (R4).
    const existingForSession = activeTurnsRef.current.get(turnSessionId);
    if (existingForSession) {
      const snapshot = inFlight;
      const synthetic = syntheticInterrupted(snapshot);
      existingForSession.ac.abort();
      try {
        await existingForSession.promise;
      } catch {
        // AbortError is expected.
      }
      if (synthetic) {
        setMessages((prev) => [...prev, synthetic]);
      }
      setInFlight(EMPTY_INFLIGHT);
    }

    const composed = composeTurnText(text, attachmentsForTurn);
    setDraft("");
    setPendingAttachments([]);
    setError(null);
    setStreaming(true);
    setInFlight(EMPTY_INFLIGHT);
    const ac = new AbortController();
    abortRef.current = ac;
    const turnPromise = sendAgentTurn({
      sessionId: turnSessionId,
      text: composed,
      signal: ac.signal,
      onEvent: (ev) => {
        // Drafts always flow to the store — its session-id filter
        // (applyDraftEventInline) drops stale-session events on its
        // own, so we never need to gate them here.
        if (isDraftEvent(ev)) {
          store.getState().applyAgentDraftEvent(ev);
          return;
        }
        // Other (UI-bearing) events: skip if the user has navigated
        // to a different scene since this turn started. The stream
        // keeps running in the background; the agent's final reply
        // still lands in DB on assistant_message_persisted, and the
        // next time the user views this scene the messages list
        // re-fetches it.
        if (turnSessionId !== activeSessionRef.current) {
          return;
        }
        handleEvent(ev);
      },
      provider: selectedModel?.provider,
      model: selectedModel?.model,
      attachmentIds: attachmentsForTurn.map((a) => a.id),
    });
    pendingTurnRef.current = turnPromise;
    activeTurnsRef.current.set(turnSessionId, {
      ac,
      promise: turnPromise,
      stamp: myStamp,
    });
    try {
      await turnPromise;
    } catch (cause) {
      // Suppress AbortError AND suppress anything if a faster barge-in
      // already replaced us — the new turn owns the UI now and our
      // late-arriving error would be misleading. Errors from a turn
      // belonging to a non-active scene are also suppressed here so
      // they don't pop a toast over the scene the user is currently
      // looking at.
        if (
          turnStampRef.current === myStamp &&
          turnSessionId === activeSessionRef.current &&
          (cause as Error).name !== "AbortError"
        ) {
          setError(cause instanceof Error ? cause.message : "Turn failed");
          void refreshSessionSnapshot(turnSessionId).catch(() => {});
        }
      } finally {
      // Deregister this turn from the per-session map only if we still
      // own the slot. A barge-in inside the same session may have
      // taken it over already.
      const cur = activeTurnsRef.current.get(turnSessionId);
      if (cur?.stamp === myStamp) {
        activeTurnsRef.current.delete(turnSessionId);
      }
      // Clear shared UI state (streaming flag, abortRef) only if BOTH
      // we're the latest turn AND the user is still viewing this
      // scene. If they navigated away, the scene-swap effect already
      // wrote the correct values for whatever scene they're on now.
      if (
        turnStampRef.current === myStamp &&
        turnSessionId === activeSessionRef.current
      ) {
        setStreaming(false);
        abortRef.current = null;
        pendingTurnRef.current = null;
      }
    }
  }

  async function submitCodexExtraction() {
    if (!sessionId || pendingAttachments.length === 0 || streaming || uploading) return;
    const attachmentsForTurn = pendingAttachments;
    const instructions = draft.trim();
    const turnSessionId = sessionId;
    const myStamp = ++turnStampRef.current;

    setDraft("");
    setPendingAttachments([]);
    setError(null);
    setStreaming(true);
    setInFlight(EMPTY_INFLIGHT);
    const ac = new AbortController();
    abortRef.current = ac;
    const turnPromise = sendCodexExtraction({
      sessionId: turnSessionId,
      attachmentIds: attachmentsForTurn.map((a) => a.id),
      instructions: instructions || undefined,
      signal: ac.signal,
      provider: selectedModel?.provider,
      model: selectedModel?.model,
      onEvent: (ev) => {
        if (isDraftEvent(ev)) {
          store.getState().applyAgentDraftEvent(ev);
          return;
        }
        if (turnSessionId !== activeSessionRef.current) {
          return;
        }
        handleEvent(ev);
      },
    });
    pendingTurnRef.current = turnPromise;
    activeTurnsRef.current.set(turnSessionId, {
      ac,
      promise: turnPromise,
      stamp: myStamp,
    });
    try {
      await turnPromise;
    } catch (cause) {
      if (
        turnStampRef.current === myStamp &&
        turnSessionId === activeSessionRef.current &&
        (cause as Error).name !== "AbortError"
      ) {
        setError(cause instanceof Error ? cause.message : "Codex 抽取失败");
        void refreshSessionSnapshot(turnSessionId).catch(() => {});
      }
    } finally {
      const cur = activeTurnsRef.current.get(turnSessionId);
      if (cur?.stamp === myStamp) {
        activeTurnsRef.current.delete(turnSessionId);
      }
      if (
        turnStampRef.current === myStamp &&
        turnSessionId === activeSessionRef.current
      ) {
        setStreaming(false);
        abortRef.current = null;
        pendingTurnRef.current = null;
      }
    }
  }

  async function handleResumeTurn() {
    if (!sessionId || streaming) return;
    const turnSessionId = sessionId;
    const myStamp = ++turnStampRef.current;
    setError(null);
    setStreaming(true);
    setInFlight(EMPTY_INFLIGHT);
    const ac = new AbortController();
    abortRef.current = ac;
    const turnPromise = resumeAgentTurn({
      sessionId: turnSessionId,
      signal: ac.signal,
      onEvent: (ev) => {
        if (isDraftEvent(ev)) {
          store.getState().applyAgentDraftEvent(ev);
          return;
        }
        if (turnSessionId !== activeSessionRef.current) return;
        handleEvent(ev);
      },
      provider: selectedModel?.provider,
      model: selectedModel?.model,
    });
    pendingTurnRef.current = turnPromise;
    activeTurnsRef.current.set(turnSessionId, {
      ac,
      promise: turnPromise,
      stamp: myStamp,
    });
    try {
      await turnPromise;
    } catch (cause) {
      if (
        turnStampRef.current === myStamp &&
        turnSessionId === activeSessionRef.current &&
        (cause as Error).name !== "AbortError"
      ) {
        setError(cause instanceof Error ? cause.message : "继续生成失败");
        void refreshSessionSnapshot(turnSessionId).catch(() => {});
      }
    } finally {
      const cur = activeTurnsRef.current.get(turnSessionId);
      if (cur?.stamp === myStamp) {
        activeTurnsRef.current.delete(turnSessionId);
      }
      if (
        turnStampRef.current === myStamp &&
        turnSessionId === activeSessionRef.current
      ) {
        setStreaming(false);
        abortRef.current = null;
        pendingTurnRef.current = null;
      }
    }
  }

  async function handleUploadFiles(files: FileList | File[]) {
    if (!activeSceneId) return;
    const list = Array.from(files);
    if (list.length === 0) return;
    setError(null);
    setUploading(true);
    try {
      // Sequential — multipart uploads are short and DuckDB serializes
      // its writes anyway. Parallelizing buys nothing and complicates
      // partial-failure handling.
      for (const file of list) {
        const att = await uploadAttachment(activeSceneId, file);
        setPendingAttachments((prev) => [...prev, att]);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "上传失败");
    } finally {
      setUploading(false);
    }
  }

  function handlePasteImages(e: ClipboardEvent<HTMLTextAreaElement>) {
    if (!sessionId || streaming || uploading) return;
    const imageFiles = Array.from(e.clipboardData.files).filter((file) =>
      file.type.startsWith("image/"),
    );
    if (imageFiles.length === 0) return;
    e.preventDefault();
    void handleUploadFiles(imageFiles);
  }

  async function removePending(att: AttachmentRead) {
    if (!activeSceneId) return;
    const ok = await requestDeleteConfirm({
      title: "移除附件？",
      body: `将从待发送列表移除「${att.filename}」并尝试删除服务器上的副本。`,
    });
    if (!ok) return;
    // Optimistic — drop from UI first; fire-and-forget the server delete
    // since a stale row in db is harmless (the agent only sees what
    // the user explicitly stitched into the turn).
    setPendingAttachments((prev) => prev.filter((a) => a.id !== att.id));
    try {
      await deleteAttachment(activeSceneId, att.id);
    } catch {
      // Surface as a soft error, not a blocking one.
    }
  }

  function cancel() {
    if (!streaming) return;
    // Flush whatever was already produced as "interrupted" so the user
    // sees what they cancelled. Backend also persists a partial via R2;
    // on next session load that canonical row replaces this local one.
    const synthetic = syntheticInterrupted(inFlight);
    abortRef.current?.abort();
    if (synthetic) {
      setMessages((prev) => [...prev, synthetic]);
    }
    setInFlight(EMPTY_INFLIGHT);
  }

  async function handleCommitDrafts() {
    if (!sessionId || sandboxBusy) return;
    // Defense-in-depth: if the user somehow lands here while a turn is
    // still streaming (e.g. via keyboard shortcut), abort the SSE first
    // so subsequent draft_* events can't race the commit RPC and leave
    // the canvas in an inconsistent (entities ↔ relations id mismatch)
    // state. The button itself is disabled during `streaming`, so this
    // is belt-and-suspenders.
    if (streaming) {
      abortRef.current?.abort();
    }
    setSandboxBusy("commit");
    setSandboxToast(null);
    setError(null);
    try {
      // Build draft→original mapping for entity replacements BEFORE the
      // commit eats the draft rows. After commit the draft's id is
      // gone, but localStorage still has the user's manual position
      // keyed under it; without migration, the now-committed original
      // would snap back to dagre's auto layout. Only entities have
      // canvas positions — relations and groups are derived.
      if (activeSceneId) {
        try {
          const { events } = await getAgentDraftItems(sessionId);
          const replacements = new Map<string, string>();
          for (const e of events) {
            if (
              e.type === "draft_entity_updated" &&
              "draft_replaces_id" in e &&
              e.draft_replaces_id
            ) {
              replacements.set(e.id, e.draft_replaces_id);
            }
          }
          migrateReplacementPositions(activeSceneId, replacements);
        } catch {
          // Best-effort — never block commit on a position migration.
        }
      }
      const summary = await commitAgentDrafts(sessionId);
      // Server-side counts are authoritative — show what actually landed
      // rather than the local optimistic count, since pure-add+delete
      // pairs in the same session collapse to zero on commit.
      setSandboxToast(`已提交 ${formatAgentChangeSummary(summary)}`);
      // Re-fetch the scene from the API to pick up the now-committed
      // rows AND drop our local draft overlays. Order matters: load
      // first so the canvas has fresh data, then clear our staged
      // tombstone/replaced ids so the originals reappear if anything
      // didn't commit.
      if (activeSceneId) {
        await store.getState().loadSceneGraph(activeSceneId);
      }
      // Refresh the scene sidebar so entity_count / relation_count badges
      // reflect what just landed. /api/scenes computes counts live (no
      // cache columns) so a single re-fetch is enough — without it the
      // sidebar still shows pre-commit numbers until the user navigates.
      void store.getState().loadScenes();
      store.getState().clearAgentDrafts();
      store.getState().bumpRevisions();
    } catch (e) {
      setError(e instanceof Error ? e.message : "提交失败");
    } finally {
      setSandboxBusy(null);
    }
  }

  async function handleDiscardDrafts() {
    if (!sessionId || sandboxBusy) return;
    if (!window.confirm("丢弃当前草稿？所有未提交的变更将被清除。")) return;
    // Same race window as handleCommitDrafts — abort the in-flight turn
    // so subsequent draft_* events don't repopulate state right after we
    // wipe it. Button is disabled during streaming; this is defense.
    if (streaming) {
      abortRef.current?.abort();
    }
    setSandboxBusy("discard");
    setSandboxToast(null);
    setError(null);
    try {
      const summary = await discardAgentDrafts(sessionId);
      setSandboxToast(`已丢弃 ${summary.total} 项变更`);
      if (activeSceneId) {
        await store.getState().loadSceneGraph(activeSceneId);
      }
      // Discard never changes committed counts, but the sidebar may have
      // shown an optimistic delta during the agent turn — refresh anyway
      // so it lines up with the canvas after the rollback.
      void store.getState().loadScenes();
      store.getState().clearAgentDrafts();
      store.getState().bumpRevisions();
    } catch (e) {
      setError(e instanceof Error ? e.message : "丢弃失败");
    } finally {
      setSandboxBusy(null);
    }
  }

  // Load scene rules whenever the active scene changes. Empty state is
  // expected for new scenes; backend returns 404 for missing scenes,
  // which we just swallow (no rules to show).
  useEffect(() => {
    if (!activeSceneId) {
      setSceneRules([]);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const res = await listSceneMemory(activeSceneId);
        if (!cancelled) setSceneRules(res.items);
      } catch {
        if (!cancelled) setSceneRules([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeSceneId]);

  async function handleAddRule() {
    if (!activeSceneId || !rulesAddText.trim() || addingRule) return;
    setAddingRule(true);
    try {
      const created = await createSceneMemory(activeSceneId, {
        text: rulesAddText.trim(),
        kind: "rule",
      });
      setSceneRules((prev) => [...prev, created]);
      setRulesAddText("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "添加规则失败");
    } finally {
      setAddingRule(false);
    }
  }

  async function handleDeleteRule(rule: SceneMemoryRead) {
    if (!activeSceneId) return;
    const preview =
      rule.text.length > 240 ? `${rule.text.slice(0, 240)}…` : rule.text;
    const ok = await requestDeleteConfirm({
      title: "删除场景规则？",
      body: `将删除：${preview}`,
    });
    if (!ok) return;
    // Optimistic — pull from UI first, fire-and-forget the server call.
    setSceneRules((prev) => prev.filter((r) => r.id !== rule.id));
    try {
      await deleteSceneMemory(activeSceneId, rule.id);
    } catch {
      // Soft-error: refetch so UI matches server.
      try {
        const res = await listSceneMemory(activeSceneId);
        setSceneRules(res.items);
      } catch {
        // give up.
      }
    }
  }

  // On mount / session swap, replay every draft on disk into the
  // store so a page refresh mid-edit doesn't lose the dashed overlay.
  // The server's /drafts/items endpoint returns rows shaped exactly
  // like the SSE events the runner emits during a live turn, so we
  // pipe them through the same applyAgentDraftEvent reducer.
  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    void (async () => {
      try {
        const { events } = await getAgentDraftItems(sessionId);
        if (cancelled) return;
        if (events.length === 0) return;
        const apply = store.getState().applyAgentDraftEvent;
        for (const e of events) apply(e);
        setSandboxToast(`已恢复 ${events.length} 项未提交草稿（上次会话）`);
      } catch {
        // Best-effort hydration — don't block conversation on it.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [sessionId, store]);

  if (!open) {
    return (
      <button
        type="button"
        className="fixed bottom-4 right-4 z-40 inline-flex items-center gap-2 rounded-full bg-violet-600 px-4 py-2 text-sm font-medium text-white shadow-lg transition hover:bg-violet-700"
        onClick={() => setOpen(true)}
        title="打开图谱编辑助手"
      >
        <Bot className="h-4 w-4" aria-hidden />
        图谱助手
        <Sparkles className="h-3 w-3 opacity-70" aria-hidden />
      </button>
    );
  }

  return (
    <aside className="fixed right-0 top-0 z-40 flex h-full w-[360px] flex-col border-l border-slate-200 bg-white shadow-xl dark:border-slate-800 dark:bg-slate-950">
      <header className="flex items-center justify-between border-b border-slate-200 px-3 py-2 dark:border-slate-800">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <Bot className="h-4 w-4 text-violet-600" aria-hidden />
          图谱助手
          {sessionUsage && sessionUsage.window > 0 ? (
            (() => {
              const pct = Math.min(
                100,
                Math.round((sessionUsage.inputTokens / sessionUsage.window) * 100),
              );
              const thresholdPct =
                sessionUsage.threshold > 0
                  ? (sessionUsage.threshold / sessionUsage.window) * 100
                  : 81.5;
              const tone =
                pct >= thresholdPct
                  ? "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300"
                  : pct >= thresholdPct * 0.6
                    ? "bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300"
                    : "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300";
              const tokensInK = (sessionUsage.inputTokens / 1000).toFixed(1);
              const windowInK = Math.round(sessionUsage.window / 1000);
              return (
                <span
                  className={`rounded px-1.5 py-0.5 text-[10px] font-normal ${tone}`}
                  title={`本轮输入 ${sessionUsage.inputTokens} token / 上限 ${sessionUsage.window}（${thresholdPct.toFixed(1)}% 触发自动压缩）`}
                >
                  上下文 {pct}% · {tokensInK}K/{windowInK}K
                </span>
              );
            })()
          ) : null}
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            aria-label="历史会话"
            title={
              streaming
                ? "等当前回合完成或取消后再切换会话"
                : "查看 / 切换历史会话"
            }
            className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-violet-600 disabled:opacity-40 dark:hover:bg-slate-800"
            onClick={() => setHistoryOpen((v) => !v)}
            disabled={!activeSceneId || streaming || switchingSession}
            aria-expanded={historyOpen}
          >
            <MessageSquare className="h-4 w-4" aria-hidden />
          </button>
          <button
            type="button"
            aria-label="新建会话"
            title="新建会话(保留当前草稿在原会话)"
            className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-violet-600 disabled:opacity-40 dark:hover:bg-slate-800"
            onClick={() => void handleNewSession()}
            disabled={!activeSceneId || creatingSession}
          >
            <MessageSquarePlus className="h-4 w-4" aria-hidden />
          </button>
          <button
            type="button"
            aria-label="收起"
            className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
            onClick={() => setOpen(false)}
          >
            <ChevronRight className="h-4 w-4" aria-hidden />
          </button>
        </div>
      </header>

      {historyOpen ? (
        <SessionHistoryPanel
          sessions={sessions}
          activeSessionId={sessionId}
          filter={historyFilter}
          onFilterChange={setHistoryFilter}
          onClose={() => setHistoryOpen(false)}
          onSelect={(id) => void handleSelectSession(id)}
          loading={switchingSession}
        />
      ) : null}

      {modelOptions.length > 0 ? (
        <div className="flex items-center gap-2 border-b border-slate-200 bg-slate-50/60 px-3 py-1.5 text-[11px] dark:border-slate-800 dark:bg-slate-900/40">
          <span className="text-slate-500 dark:text-slate-400">模型</span>
          <select
            aria-label="选择模型"
            value={selectedModelKey ?? ""}
            disabled={streaming}
            onChange={(e) => handleModelChange(e.target.value)}
            className="flex-1 rounded border border-slate-300 bg-white px-1.5 py-0.5 text-[11px] text-slate-800 focus:border-violet-400 focus:outline-none focus:ring-1 focus:ring-violet-400 disabled:opacity-60 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
          >
            {modelOptions.map((o) => {
              const key = `${o.provider}:${o.model}`;
              const suffix = o.disabled ? " (未配置)" : "";
              return (
                <option
                  key={key}
                  value={key}
                  disabled={o.disabled}
                  title={o.disabled_reason ?? o.description ?? undefined}
                >
                  {o.label}
                  {suffix}
                </option>
              );
            })}
          </select>
          {selectedModel?.description ? (
            <span
              className="hidden text-[10px] text-slate-400 sm:inline"
              title={selectedModel.description}
            >
              · {selectedModel.model}
            </span>
          ) : null}
        </div>
      ) : null}

      {/* Sandbox bar — kept permanent so the user always has a visible
          commit/discard surface for whatever the agent stages (entities,
          relations, groups, issues, solutions). When draftCount === 0 the
          row dims and buttons disable, but the count badge stays put so
          there's no surprise when upsert_solution / upsert_issue silently
          stage rows the canvas doesn't render. */}
      {activeSceneId ? (
        draftCount > 0 ? (
          <div className="flex items-center justify-between gap-2 border-b border-violet-200 bg-violet-50 px-3 py-1.5 text-[11px] dark:border-violet-900/50 dark:bg-violet-950/30">
            <span className="flex items-center gap-1.5 text-violet-800 dark:text-violet-200">
              <Sparkles className="h-3 w-3" aria-hidden />
              草稿中 <strong>{draftCount}</strong> 项变更
            </span>
            <div className="flex gap-1">
              <button
                type="button"
                className="inline-flex items-center gap-1 rounded bg-violet-600 px-2 py-0.5 text-[11px] font-medium text-white hover:bg-violet-700 disabled:opacity-50"
                onClick={() => void handleCommitDrafts()}
                disabled={!sessionId || sandboxBusy !== null || streaming}
                title={
                  streaming
                    ? "agent 正在生成…等当前回合完成或点 ✋ 取消后再提交"
                    : "把所有草稿正式落库"
                }
              >
                <Check className="h-3 w-3" aria-hidden />
                {sandboxBusy === "commit" ? "提交中…" : "提交"}
              </button>
              <button
                type="button"
                className="inline-flex items-center gap-1 rounded border border-violet-400 bg-white px-2 py-0.5 text-[11px] text-violet-700 hover:bg-violet-100 disabled:opacity-50 dark:bg-slate-900 dark:text-violet-300"
                onClick={() => void handleDiscardDrafts()}
                disabled={!sessionId || sandboxBusy !== null || streaming}
                title={
                  streaming
                    ? "agent 正在生成…等当前回合完成或点 ✋ 取消后再丢弃"
                    : "丢弃所有未提交草稿"
                }
              >
                <Trash2 className="h-3 w-3" aria-hidden />
                {sandboxBusy === "discard" ? "丢弃中…" : "丢弃"}
              </button>
            </div>
          </div>
        ) : sandboxToast ? (
          <div className="border-b border-emerald-200 bg-emerald-50 px-3 py-1 text-[11px] text-emerald-800 dark:border-emerald-900/50 dark:bg-emerald-950/30 dark:text-emerald-200">
            {sandboxToast}
          </div>
        ) : (
          <div className="flex items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-3 py-1.5 text-[11px] text-slate-500 dark:border-slate-800 dark:bg-slate-900/40 dark:text-slate-400">
            <span className="flex items-center gap-1.5">
              <Sparkles className="h-3 w-3 opacity-50" aria-hidden />
              草稿中 <strong>0</strong> 项变更
            </span>
            <div className="flex gap-1">
              <button
                type="button"
                className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] text-slate-400 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-500"
                disabled
                title="agent 还没暂存任何草稿"
              >
                <Check className="h-3 w-3" aria-hidden />
                提交
              </button>
              <button
                type="button"
                className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] text-slate-400 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-500"
                disabled
                title="agent 还没暂存任何草稿"
              >
                <Trash2 className="h-3 w-3" aria-hidden />
                丢弃
              </button>
            </div>
          </div>
        )
      ) : null}

      {!activeSceneId ? (
        <div className="flex flex-1 items-center justify-center p-6 text-center text-xs text-slate-500">
          请先在左侧选择一个场景
        </div>
      ) : (
        <>
          <div
            className="border-b border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900/40"
            data-testid="scene-rules"
          >
            <button
              type="button"
              className="flex w-full items-center justify-between px-3 py-1.5 text-[11px] font-medium text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
              onClick={() => setRulesOpen((o) => !o)}
              aria-expanded={rulesOpen}
            >
              <span className="flex items-center gap-1.5">
                <Pin className="h-3 w-3 text-violet-600" aria-hidden />
                场景规则
                <span className="rounded bg-slate-200 px-1 text-slate-600 dark:bg-slate-700 dark:text-slate-300">
                  {sceneRules.length}
                </span>
              </span>
              {rulesOpen ? (
                <ChevronDown className="h-3 w-3" aria-hidden />
              ) : (
                <ChevronRight className="h-3 w-3" aria-hidden />
              )}
            </button>
            {rulesOpen ? (
              <div className="space-y-1 px-3 pb-2 text-[11px]">
                {sceneRules.length === 0 ? (
                  <p className="text-slate-500">
                    暂无规则。向 agent 说"记住:..."或在下方手动添加。
                  </p>
                ) : (
                  sceneRules.map((rule) => (
                    <div
                      key={rule.id}
                      className="flex items-start gap-1.5 rounded bg-white px-2 py-1 dark:bg-slate-950"
                      data-testid="scene-rule-row"
                    >
                      <span className="mt-0.5 rounded bg-violet-100 px-1 text-[10px] text-violet-700 dark:bg-violet-900/40 dark:text-violet-200">
                        {rule.kind}
                      </span>
                      <span className="flex-1 leading-tight text-slate-700 dark:text-slate-200">
                        {rule.text}
                      </span>
                      <button
                        type="button"
                        aria-label={`删除规则 ${rule.id}`}
                        className="rounded p-0.5 text-slate-400 hover:bg-red-100 hover:text-red-600 dark:hover:bg-red-950/30"
                        onClick={() => void handleDeleteRule(rule)}
                      >
                        <X className="h-3 w-3" aria-hidden />
                      </button>
                    </div>
                  ))
                )}
                <div className="flex items-center gap-1 pt-0.5">
                  <input
                    type="text"
                    value={rulesAddText}
                    onChange={(e) => setRulesAddText(e.target.value)}
                    placeholder="新增规则,例如:具体公司归到大颗粒度"
                    className="flex-1 rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[11px] focus:border-violet-400 focus:outline-none dark:border-slate-700 dark:bg-slate-900"
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        void handleAddRule();
                      }
                    }}
                  />
                  <button
                    type="button"
                    aria-label="添加规则"
                    className="rounded bg-violet-600 px-1.5 py-0.5 text-white hover:bg-violet-700 disabled:opacity-40"
                    disabled={!rulesAddText.trim() || addingRule}
                    onClick={() => void handleAddRule()}
                  >
                    <Plus className="h-3 w-3" aria-hidden />
                  </button>
                </div>
              </div>
            ) : null}
          </div>
          <div
            ref={scrollRef}
            className="flex-1 space-y-3 overflow-y-auto px-3 py-3 text-sm"
          >
            {messages.length === 0 && !streaming ? (
              <EmptyState />
            ) : null}
            {messages.map((m) => (
              <MessageBubble key={m.id} message={m} />
            ))}
            {streaming ? (
              <InFlightBubble inFlight={inFlight} />
            ) : null}
            {error ? (
              <p className="rounded-md bg-red-50 px-2 py-1.5 text-xs text-red-700 dark:bg-red-950/30 dark:text-red-300">
                {error}
              </p>
            ) : null}
            {latestRecoverableMessage && !streaming ? (
              <div className="rounded-md border border-amber-200 bg-amber-50 px-2 py-2 text-xs text-amber-900 dark:border-amber-900/50 dark:bg-amber-950/30 dark:text-amber-200">
                <div className="flex items-center justify-between gap-2">
                  <span>工具结果已保存，回答可继续。</span>
                  <button
                    type="button"
                    className="inline-flex items-center gap-1 rounded bg-amber-600 px-2 py-1 text-[11px] font-medium text-white hover:bg-amber-700 disabled:opacity-50"
                    onClick={() => void handleResumeTurn()}
                    disabled={!sessionId || streaming}
                  >
                    <Send className="h-3 w-3" aria-hidden />
                    继续生成
                  </button>
                </div>
              </div>
            ) : null}
            {compactNotice ? (
              <p className="rounded-md bg-violet-50 px-2 py-1.5 text-xs text-violet-700 dark:bg-violet-950/30 dark:text-violet-300">
                📦 {compactNotice}
              </p>
            ) : null}
            {dedupNotice ? (
              <p
                className={
                  dedupNotice.tone === "warning"
                    ? "rounded-md bg-amber-50 px-2 py-1.5 text-xs text-amber-800 dark:bg-amber-950/30 dark:text-amber-300"
                    : "rounded-md bg-sky-50 px-2 py-1.5 text-xs text-sky-700 dark:bg-sky-950/30 dark:text-sky-300"
                }
              >
                {dedupNotice.text}
              </p>
            ) : null}
          </div>

          <form
            onSubmit={submit}
            onDragOver={(e) => {
              if (!sessionId || streaming) return;
              if (e.dataTransfer.types.includes("Files")) {
                e.preventDefault();
                setDragOver(true);
              }
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              setDragOver(false);
              if (!sessionId || streaming) return;
              if (e.dataTransfer.files.length > 0) {
                e.preventDefault();
                void handleUploadFiles(e.dataTransfer.files);
              }
            }}
            className={[
              "border-t p-2",
              dragOver
                ? "border-violet-400 bg-violet-50 dark:bg-violet-950/20"
                : "border-slate-200 dark:border-slate-800",
            ].join(" ")}
          >
            <div
              className="mb-2 flex flex-wrap items-center gap-1.5"
              data-testid="pending-attachments"
            >
              {pendingAttachments.length > 0 || uploading ? (
                <>
                  {pendingAttachments.map((att) => (
                    <span
                      key={att.id}
                      className="inline-flex max-w-full items-center gap-1 rounded-full border border-violet-200 bg-violet-50 px-2 py-0.5 text-[11px] text-violet-800 dark:border-violet-900/60 dark:bg-violet-950/30 dark:text-violet-200"
                      title={`${att.filename} · ${formatBytes(att.size_bytes)}`}
                    >
                      <FileText className="h-3 w-3 flex-shrink-0" aria-hidden />
                      <span className="truncate">{att.filename}</span>
                      <span className="opacity-60">{formatBytes(att.size_bytes)}</span>
                      <button
                        type="button"
                        aria-label={`移除 ${att.filename}`}
                        className="rounded-full p-0.5 text-violet-500 hover:bg-violet-200 hover:text-violet-900 dark:hover:bg-violet-900/40"
                        onClick={() => void removePending(att)}
                      >
                        <X className="h-3 w-3" aria-hidden />
                      </button>
                    </span>
                  ))}
                  {uploading ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                      <Sparkles className="h-3 w-3 animate-pulse" aria-hidden />
                      上传中…
                    </span>
                  ) : null}
                </>
              ) : null}
              <button
                type="button"
                aria-label="Codex 抽取"
                title="使用本机 Codex / ChatGPT 额度抽取关系"
                disabled={
                  !sessionId ||
                  streaming ||
                  uploading ||
                  pendingAttachments.length === 0
                }
                onClick={() => void submitCodexExtraction()}
                className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
              >
                <Sparkles className="h-3 w-3" aria-hidden />
                Codex 抽取
              </button>
            </div>
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".txt,.md,.markdown,.csv,.json,.pdf,.docx,image/*"
              className="hidden"
              data-testid="file-input"
              onChange={(e) => {
                if (e.target.files) void handleUploadFiles(e.target.files);
                // Reset so picking the same filename twice still fires.
                e.target.value = "";
              }}
            />
            <div className="flex items-end gap-2">
              <button
                type="button"
                aria-label="上传文件"
                title="上传文件或图片 (txt / md / pdf / docx / image)"
                className="rounded-md border border-slate-200 bg-white p-2 text-slate-600 hover:bg-slate-100 disabled:opacity-40 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
                disabled={streaming || !sessionId || uploading}
                onClick={() => fileInputRef.current?.click()}
              >
                <Paperclip className="h-4 w-4" aria-hidden />
              </button>
              <textarea
                rows={2}
                placeholder={
                  streaming
                    ? "Agent 正在回复…直接打字 + Enter 可打断并提交新问题"
                    : pendingAttachments.length > 0
                      ? "敲回车直接发送默认抽取 prompt,或自己写一句..."
                      : "问点什么... 比如 '这个场景里有几个支付方？'"
                }
                className="flex-1 resize-none rounded-md border border-slate-200 bg-white px-2 py-1.5 text-sm focus:border-violet-400 focus:outline-none focus:ring-1 focus:ring-violet-400 dark:border-slate-700 dark:bg-slate-900"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onPaste={handlePasteImages}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    if (draft.trim() || pendingAttachments.length > 0) {
                      void submit(e as unknown as FormEvent<HTMLFormElement>);
                    }
                  }
                }}
                disabled={!sessionId}
              />
              {streaming && !draft.trim() && pendingAttachments.length === 0 ? (
                <button
                  type="button"
                  className="rounded-md bg-slate-200 p-2 text-slate-700 hover:bg-slate-300 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
                  onClick={cancel}
                  title="取消当前回复"
                >
                  <X className="h-4 w-4" aria-hidden />
                </button>
              ) : (
                <button
                  type="submit"
                  className="rounded-md bg-violet-600 p-2 text-white hover:bg-violet-700 disabled:opacity-40"
                  disabled={
                    (!draft.trim() && pendingAttachments.length === 0) ||
                    !sessionId ||
                    uploading
                  }
                  title={streaming ? "打断当前回复并发送 (Enter)" : "发送 (Enter)"}
                >
                  <Send className="h-4 w-4" aria-hidden />
                </button>
              )}
            </div>
          </form>
        </>
      )}
    </aside>
  );
}

function EmptyState() {
  return (
    <div className="rounded-md border border-dashed border-slate-300 px-3 py-4 text-center text-xs text-slate-500 dark:border-slate-700">
      <MessageSquare className="mx-auto mb-1 h-4 w-4 opacity-50" aria-hidden />
      <p>可以问问题，也可以让我帮忙改图。</p>
      <p className="mt-1 opacity-60">
        改动目前为草稿状态，画布上会显示为虚线半透明。确认无误后点击右下角"提交"保存，或点击"丢弃"撤销。
      </p>
    </div>
  );
}

function MessageBubble({ message }: { message: AgentMessageRead }) {
  const isUser = message.role === "user";
  const textBlocks = message.content.filter(
    (b): b is Extract<ContentBlock, { type: "text" }> => b.type === "text",
  );
  const toolUseBlocks = message.content.filter(
    (b): b is Extract<ContentBlock, { type: "tool_use" }> =>
      b.type === "tool_use",
  );
  const toolResultBlocks = message.content.filter(
    (b): b is Extract<ContentBlock, { type: "tool_result" }> =>
      b.type === "tool_result",
  );
  const imageBlocks = message.content.filter((b) => b.type === "image");

  // Tool-result-only messages are the runner's plumbing — render as a
  // compact summary, not as a "user said" bubble.
  if (toolResultBlocks.length > 0 && textBlocks.length === 0) {
    return (
      <div className="ml-2 text-[10px] text-slate-400">
        ↳ 工具返回结果（{toolResultBlocks.length}）
      </div>
    );
  }

  return (
    <div className={isUser ? "flex justify-end" : "flex justify-start"}>
      <div
        className={[
          "max-w-[85%] space-y-1.5 rounded-lg px-3 py-2",
          isUser
            ? "bg-violet-600 text-white"
            : "bg-slate-100 text-slate-900 dark:bg-slate-800 dark:text-slate-100",
        ].join(" ")}
      >
        {textBlocks.map((b, i) => (
          <MarkdownRenderer
            key={i}
            text={b.text}
            tone={isUser ? "user" : "assistant"}
          />
        ))}
        {imageBlocks.length > 0 ? (
          <div
            className={[
              "inline-flex rounded border px-2 py-0.5 text-[11px]",
              isUser
                ? "border-white/30 bg-white/10 text-white"
                : "border-slate-300 bg-white/50 text-slate-600 dark:border-slate-600 dark:bg-slate-900/30 dark:text-slate-300",
            ].join(" ")}
          >
            已传入 {imageBlocks.length} 张图片
          </div>
        ) : null}
        {toolUseBlocks.length > 0 ? (
          <SettledToolCalls
            blocks={toolUseBlocks}
            embedded={!isUser}
          />
        ) : null}
      </div>
    </div>
  );
}

// Slice M.1 — once a turn is settled, the streaming bubble has
// already shown the user what was running. The historical message
// shouldn't keep all those cards expanded — it's noise after the
// answer is in. Collapse to a single chip; click to peek when needed.
function SettledToolCalls({
  blocks,
  embedded,
}: {
  blocks: Array<Extract<ContentBlock, { type: "tool_use" }>>;
  embedded: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div
      className={[
        "rounded border text-[11px]",
        embedded
          ? "border-slate-300 bg-white/40 dark:border-slate-600 dark:bg-slate-900/30"
          : "border-violet-200 bg-violet-50",
      ].join(" ")}
    >
      <button
        type="button"
        className="flex w-full items-center gap-1 px-2 py-1 font-mono text-left opacity-80 hover:opacity-100"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
      >
        {open ? (
          <ChevronDown className="h-3 w-3" aria-hidden />
        ) : (
          <ChevronRight className="h-3 w-3" aria-hidden />
        )}
        <span>🛠 {blocks.length} 个工具调用</span>
      </button>
      {open ? (
        <div className="space-y-1 px-1.5 pb-1.5">
          {blocks.map((b) => (
            <ToolCallCard
              key={b.id}
              toolName={b.name}
              input={b.input}
              embedded={embedded}
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}

function InFlightBubble({ inFlight }: { inFlight: InFlight }) {
  const hasText = inFlight.text.length > 0;
  const hasThinking = inFlight.thinking.length > 0;
  const hasTools = inFlight.toolCalls.length > 0;
  const hasPhases = inFlight.phaseLog.length > 0;
  // "Output has started" = any user-facing answer material has begun
  // streaming. Once true, the live thinking trail is no longer the
  // primary signal — it collapses to a tiny pill (still expandable
  // for power users who want to peek at the model's reasoning).
  const hasOutput =
    hasText || inFlight.toolCalls.some((t) => t.result !== undefined);
  if (!hasText && !hasThinking && !hasTools && !hasPhases) {
    return (
      <div className="flex justify-start">
        <div className="rounded-lg bg-slate-100 px-3 py-2 text-xs italic text-slate-500 dark:bg-slate-800">
          助手正在思考...
        </div>
      </div>
    );
  }
  const { visible: visibleToolCalls, hiddenCount: hiddenToolCount } =
    selectVisibleToolCalls(inFlight.toolCalls, TOOL_CALL_WINDOW_MAX);
  return (
    <div className="flex justify-start">
      <div className="max-w-[85%] space-y-1.5 rounded-lg bg-slate-100 px-3 py-2 text-slate-900 dark:bg-slate-800 dark:text-slate-100">
        {hasPhases ? <CodexPhaseList entries={inFlight.phaseLog} /> : null}
        {hasThinking ? (
          <ThinkingTrail text={inFlight.thinking} settled={hasOutput} />
        ) : null}
        {hiddenToolCount > 0 ? (
          <div
            className="rounded border border-dashed border-slate-300 bg-slate-50 px-2 py-0.5 text-[10px] italic text-slate-500 dark:border-slate-600 dark:bg-slate-900/30 dark:text-slate-400"
            title={`已隐藏 ${hiddenToolCount} 条更早的工具调用,只保留最近 ${TOOL_CALL_WINDOW_MAX} 条以避免占满聊天区域`}
          >
            ⋯ 已折叠 {hiddenToolCount} 条更早的工具调用
          </div>
        ) : null}
        {visibleToolCalls.map((tc) => (
          <ToolCallCard
            key={tc.toolUseId}
            toolName={tc.toolName}
            input={tc.input}
            result={tc.result}
            error={tc.error}
            embedded
          />
        ))}
        {hasText ? (
          <div className="relative">
            <MarkdownRenderer text={inFlight.text} tone="assistant" />
            <span className="ml-0.5 inline-block h-3 w-0.5 animate-pulse bg-violet-500" />
          </div>
        ) : null}
      </div>
    </div>
  );
}

/**
 * Codex extraction phase list — collapses repeated `phase` SSE entries
 * to one row per unique phase, preserving first-seen order. Earlier
 * builds appended every phase event onto the thinking-trail string,
 * which made progress markers and the model's natural-language reasoning
 * fight for the same surface. Splitting them keeps each readable.
 */
function CodexPhaseList({
  entries,
}: {
  entries: Array<{ phase: string; progress: number }>;
}) {
  if (entries.length === 0) return null;
  const ordered: Array<{ phase: string; progress: number }> = [];
  const indexByPhase = new Map<string, number>();
  for (const entry of entries) {
    const existing = indexByPhase.get(entry.phase);
    if (existing === undefined) {
      indexByPhase.set(entry.phase, ordered.length);
      ordered.push(entry);
    } else {
      ordered[existing] = entry;
    }
  }
  const lastIdx = ordered.length - 1;
  return (
    <div className="rounded border border-violet-200 bg-violet-50/40 p-1.5 text-[11px] dark:border-violet-900/40 dark:bg-violet-950/20">
      <div className="mb-0.5 font-medium text-violet-700 dark:text-violet-300">
        Codex 抽取进度
      </div>
      <ol className="space-y-0.5">
        {ordered.map((entry, i) => {
          const isLast = i === lastIdx;
          const isDone = !isLast || entry.progress >= 100;
          const marker = isDone ? "✓" : isLast ? "●" : "○";
          return (
            <li
              key={entry.phase}
              className="flex items-center gap-1.5 text-slate-700 dark:text-slate-300"
            >
              <span
                aria-hidden
                className={`inline-flex w-3 justify-center ${
                  isDone
                    ? "text-emerald-600 dark:text-emerald-400"
                    : "animate-pulse text-violet-600 dark:text-violet-400"
                }`}
              >
                {marker}
              </span>
              <span className="flex-1 truncate">
                {formatCodexPhase(entry.phase, entry.progress)}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/**
 * Thinking trail — visible during reasoning, collapsed-by-default once
 * any output has arrived. After the turn fully completes the parent
 * (InFlightBubble) unmounts and the trail is gone entirely; this matches
 * the user-stated requirement "推理路径要在推理结束之后隐藏".
 *
 * Power-user affordance: a chevron toggle on the pill lets you peek at
 * the live token stream. Default state flips: expanded while still
 * reasoning, collapsed once output starts.
 */
function ThinkingTrail({
  text,
  settled,
}: {
  text: string;
  settled: boolean;
}) {
  // Auto-collapse exactly once when output starts. After that, respect
  // user's explicit toggle. This avoids the trail snapping shut while
  // the user is mid-read.
  const [open, setOpen] = useState(true);
  const prevSettled = useRef(settled);
  useEffect(() => {
    let cancelled = false;
    if (settled && !prevSettled.current) {
      queueMicrotask(() => {
        if (!cancelled) setOpen(false);
      });
    }
    prevSettled.current = settled;
    return () => { cancelled = true; };
  }, [settled]);
  return (
    <div className="text-[10px] text-blue-700 dark:text-blue-300">
      <button
        type="button"
        className="inline-flex items-center gap-1 rounded px-1 py-0.5 italic hover:bg-blue-50 dark:hover:bg-blue-950/30"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
      >
        {open ? (
          <ChevronDown className="h-2.5 w-2.5" aria-hidden />
        ) : (
          <ChevronRight className="h-2.5 w-2.5" aria-hidden />
        )}
        💭{settled ? " 已推理" : " 推理中"} {text.length} 字
      </button>
      {open ? (
        <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap rounded bg-blue-50/40 p-1.5 text-[10px] not-italic text-blue-900 dark:bg-blue-950/20 dark:text-blue-200">
          {text}
        </pre>
      ) : null}
    </div>
  );
}

function ToolCallCard({
  toolName,
  input,
  result,
  error,
  embedded,
}: {
  toolName: string;
  input: Record<string, unknown>;
  result?: unknown;
  error?: string;
  embedded: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const inputPreview = useMemo(() => {
    const keys = Object.keys(input);
    if (keys.length === 0) return "()";
    return `(${keys.map((k) => `${k}=${formatValue(input[k])}`).join(", ")})`;
  }, [input]);
  const status = error ? "❌" : result !== undefined ? "✅" : "⏳";
  return (
    <div
      className={[
        "rounded border text-[11px]",
        embedded
          ? "border-slate-300 bg-white/60 dark:border-slate-600 dark:bg-slate-900/40"
          : "border-violet-200 bg-violet-50",
        "px-2 py-1",
      ].join(" ")}
    >
      <button
        type="button"
        className="flex w-full items-center gap-1 font-mono text-left"
        onClick={() => setExpanded((v) => !v)}
      >
        <span>{status}</span>
        <span className="text-violet-700 dark:text-violet-300">{toolName}</span>
        <span className="opacity-60">{inputPreview}</span>
      </button>
      {expanded ? (
        <pre className="mt-1 max-h-40 overflow-auto rounded bg-slate-900 px-1.5 py-1 text-[10px] text-slate-100">
          {error
            ? error
            : result !== undefined
              ? JSON.stringify(result, null, 2)
              : JSON.stringify(input, null, 2)}
        </pre>
      ) : null}
    </div>
  );
}

function formatValue(v: unknown): string {
  if (typeof v === "string") return `"${v.length > 20 ? `${v.slice(0, 20)}...` : v}"`;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  if (v === null) return "null";
  return Array.isArray(v) ? `[${v.length}]` : "{...}";
}

function formatSessionTimestamp(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const now = new Date();
  const diffMs = now.getTime() - d.getTime();
  const diffMin = Math.floor(diffMs / 60_000);
  if (diffMin < 1) return "刚刚";
  if (diffMin < 60) return `${diffMin} 分钟前`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr} 小时前`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 30) return `${diffDay} 天前`;
  return d.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });
}

function SessionHistoryPanel({
  sessions,
  activeSessionId,
  filter,
  onFilterChange,
  onClose,
  onSelect,
  loading,
}: {
  sessions: AgentSessionRead[];
  activeSessionId: string | null;
  filter: string;
  onFilterChange: (v: string) => void;
  onClose: () => void;
  onSelect: (id: string) => void;
  loading: boolean;
}) {
  const filterLower = filter.trim().toLowerCase();
  const visible = filterLower
    ? sessions.filter((s) =>
        ((s.title ?? "") + " " + s.id).toLowerCase().includes(filterLower),
      )
    : sessions;
  return (
    <div className="border-b border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900/60">
      <div className="flex items-center gap-2 px-3 py-1.5">
        <input
          type="text"
          value={filter}
          onChange={(e) => onFilterChange(e.target.value)}
          placeholder="搜索会话标题…"
          aria-label="搜索会话"
          className="flex-1 rounded border border-slate-300 bg-white px-2 py-1 text-[12px] focus:border-violet-400 focus:outline-none focus:ring-1 focus:ring-violet-400 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
        />
        <button
          type="button"
          aria-label="关闭历史"
          onClick={onClose}
          className="rounded p-1 text-slate-400 hover:bg-slate-200 hover:text-slate-700 dark:hover:bg-slate-800"
        >
          <X className="h-3.5 w-3.5" aria-hidden />
        </button>
      </div>
      <div className="max-h-64 overflow-y-auto px-1.5 pb-2">
        {visible.length === 0 ? (
          <p className="px-3 py-2 text-[11px] text-slate-500">
            {sessions.length === 0 ? "本场景暂无历史会话" : "无匹配项"}
          </p>
        ) : (
          <ul className="flex flex-col gap-0.5">
            {visible.map((s) => {
              const isActive = s.id === activeSessionId;
              return (
                <li key={s.id}>
                  <button
                    type="button"
                    onClick={() => onSelect(s.id)}
                    disabled={loading}
                    className={`flex w-full flex-col gap-0.5 rounded px-2 py-1.5 text-left text-[12px] transition disabled:opacity-50 ${
                      isActive
                        ? "bg-violet-100 text-violet-900 dark:bg-violet-900/30 dark:text-violet-100"
                        : "hover:bg-slate-100 dark:hover:bg-slate-800"
                    }`}
                  >
                    <span className="truncate font-medium">
                      {s.title?.trim() ? s.title : "（未命名会话）"}
                      {isActive ? (
                        <span className="ml-1 text-[10px] font-normal text-violet-600 dark:text-violet-300">
                          · 当前
                        </span>
                      ) : null}
                    </span>
                    <span className="text-[10px] text-slate-500 dark:text-slate-400">
                      {formatSessionTimestamp(s.created_at)} · {s.id.slice(0, 8)}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
