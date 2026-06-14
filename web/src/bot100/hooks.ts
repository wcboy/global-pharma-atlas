/**
 * Conversation actions hook — bridges the Zustand store to network I/O.
 *
 * Each call (sendMessage / abortActive / hydrate / etc) reads the active
 * conv slice from the store, makes the right fetch, and pushes updates
 * back into the store. This keeps the store dumb (pure state) and lets
 * components stay declarative.
 */
import { useCallback, useMemo } from "react";

import {
  abortStream,
  compactConversation,
  countTokens,
  createConversation as apiCreate,
  deleteConvFile,
  deleteConversation as apiDelete,
  getConversation,
  listConversations,
  rewindConversation as apiRewind,
  sendConvChat,
  updateConversation,
  uploadFile as apiUpload,
  type Bot100Api,
  type CompactResult,
} from "./api";
import { recomputeKeepCounts, useConversationStore } from "./store";
import type { ChatMessage, ChatStreamEvent, ChatTurn, ConversationMeta } from "./types";

const _MAX_TOOL_JSON_CHARS = 12_000;

/** Approximate Anthropic-style history for /tokens/count (incl. tools + streaming text). */
function turnsToCountMessages(turns: ChatTurn[]): ChatMessage[] {
  return turns.map((t): ChatMessage => {
    if (t.role === "user") {
      return { role: "user", content: t.text };
    }
    const parts: string[] = [];
    if (t.text) parts.push(t.text);
    if (t.thinking) {
      parts.push(`<thinking>\n${t.thinking}\n</thinking>`);
    }
    for (const tc of t.toolCalls) {
      let inp: string;
      try {
        inp = JSON.stringify(tc.input).slice(0, _MAX_TOOL_JSON_CHARS);
      } catch {
        inp = String(tc.input).slice(0, _MAX_TOOL_JSON_CHARS);
      }
      parts.push(`<tool name="${tc.name}">\n${inp}\n</tool>`);
      if (tc.result) {
        if (tc.result.status === "success" && tc.result.output != null) {
          try {
            const raw = JSON.stringify(tc.result.output);
            parts.push(`<tool_result>\n${raw.slice(0, _MAX_TOOL_JSON_CHARS)}\n</tool_result>`);
          } catch {
            parts.push("<tool_result>(unserializable)</tool_result>");
          }
        } else {
          const err = (tc.result.error ?? tc.result.status ?? "failed").toString();
          parts.push(`<tool_result status="failed">\n${err.slice(0, 2000)}\n</tool_result>`);
        }
      }
    }
    return { role: "assistant", content: parts.join("\n\n") || "(empty assistant turn)" };
  });
}

function newTurnId(): string {
  return `t_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

export function useConversationActions(apiBaseUrl: string) {
  const api: Bot100Api = useMemo(() => ({ baseUrl: apiBaseUrl }), [apiBaseUrl]);
  const store = useConversationStore;

  const refreshList = useCallback(
    async (search = "") => {
      const list = await listConversations(api, { search });
      store.getState().setList(list);
      return list;
    },
    [api, store],
  );

  const ensureHydrated = useCallback(
    async (convId: string) => {
      const cur = store.getState().conversations[convId];
      if (cur) return cur;
      const detail = await getConversation(api, convId);
      const { messages, ...meta } = detail;
      store.getState().hydrateConversation(meta as ConversationMeta, messages);
      return store.getState().conversations[convId];
    },
    [api, store],
  );

  const newConversation = useCallback(
    async (init: { title?: string; provider?: string | null; system?: string } = {}) => {
      const meta = await apiCreate(api, init);
      store.getState().upsertMeta(meta);
      store.getState().hydrateConversation(meta, []);
      store.getState().setActive(meta.conv_id);
      return meta;
    },
    [api, store],
  );

  const switchTo = useCallback(
    async (convId: string) => {
      await ensureHydrated(convId);
      store.getState().setActive(convId);
    },
    [ensureHydrated, store],
  );

  const renameConversation = useCallback(
    async (convId: string, title: string) => {
      const meta = await updateConversation(api, convId, { title });
      store.getState().upsertMeta(meta);
      return meta;
    },
    [api, store],
  );

  const deleteConversationAction = useCallback(
    async (convId: string) => {
      // Abort any active stream first
      const cur = store.getState().conversations[convId];
      if (cur?.abortController) cur.abortController.abort();
      await apiDelete(api, convId);
      store.getState().removeFromList(convId);
    },
    [api, store],
  );

  const sendMessage = useCallback(
    async (
      convId: string,
      userText: string,
      opts: { provider?: string | null; maxTurns?: number; fileIds?: string[] } = {},
    ) => {
      const cur = store.getState().conversations[convId];
      if (!cur) throw new Error(`Conversation ${convId} not loaded`);
      if (cur.streaming) throw new Error("Stream already in flight");
      const providerForCount = opts.provider ?? cur.meta.provider ?? null;

      const userTurn: ChatTurn = {
        id: newTurnId(),
        role: "user",
        text: userText,
        thinking: "",
        toolCalls: [],
        isStreaming: false,
      };
      const assistantTurn: ChatTurn = {
        id: newTurnId(),
        role: "assistant",
        text: "",
        thinking: "",
        toolCalls: [],
        isStreaming: true,
      };

      const ac = new AbortController();
      store.getState().beginStream(convId, ac, userTurn, assistantTurn);

      try {
        await sendConvChat({
          api,
          convId,
          userMessage: userText,
          provider: opts.provider ?? cur.meta.provider ?? null,
          maxTurns: opts.maxTurns ?? 12,
          fileIds: opts.fileIds ?? cur.pendingFileIds,
          signal: ac.signal,
          onEvent: (ev: ChatStreamEvent) => {
            store.getState().applyStreamEvent(convId, ev);
          },
        });
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        // AbortError is expected on user-initiated stops — don't surface
        if (!msg.toLowerCase().includes("abort")) {
          store.getState().recordError(convId, msg);
        }
      } finally {
        store.getState().endStream(convId);
        const snap = store.getState().conversations[convId];
        if (snap) {
          const msgs = turnsToCountMessages(snap.turns);
          if (snap.inputDraft.trim()) {
            msgs.push({ role: "user", content: snap.inputDraft });
          }
          void countTokens(api, {
            messages: msgs,
            provider: providerForCount,
            conv_id: convId,
            system: snap.meta.system ?? "",
          })
            .then((est) => store.getState().setTokenEstimate(convId, est))
            .catch(() => {});
        }
      }
    },
    [api, store],
  );

  const abortActive = useCallback(
    async (convId: string) => {
      const cur = store.getState().conversations[convId];
      if (!cur) return;
      // Cooperative server-side cancel — fire-and-forget; the SSE generator
      // will emit `interrupted` then `done`, persist any partial state, and
      // clean up. The client AbortController is the back-pressure fallback.
      if (cur.activeRequestId) {
        void abortStream(api, cur.activeRequestId);
      }
      cur.abortController?.abort();
    },
    [api, store],
  );

  const stopAndSend = useCallback(
    async (convId: string, nextText: string, opts: { provider?: string | null } = {}) => {
      const cur = store.getState().conversations[convId];
      if (!cur) return;
      if (cur.streaming) {
        await abortActive(convId);
        // Wait one tick so endStream runs and re-enables sending
        await new Promise<void>((r) => setTimeout(r, 50));
      }
      await sendMessage(convId, nextText, opts);
    },
    [abortActive, sendMessage, store],
  );

  const uploadFile = useCallback(
    async (convId: string, file: File) => {
      const fm = await apiUpload(api, convId, file);
      store.getState().attachFile(convId, fm);
      return fm;
    },
    [api, store],
  );

  const removeFile = useCallback(
    async (convId: string, fileId: string) => {
      await deleteConvFile(api, convId, fileId);
      store.getState().removePendingFile(convId, fileId);
      // Also drop from meta.files to keep UI clean
      const cur = store.getState().conversations[convId];
      if (cur) {
        const meta = {
          ...cur.meta,
          files: cur.meta.files.filter((f) => f.file_id !== fileId),
        };
        store.getState().upsertMeta(meta);
      }
    },
    [api, store],
  );

  const refreshTokenEstimate = useCallback(
    async (convId: string, draft: string, providerOverride: string | null = null) => {
      const cur = store.getState().conversations[convId];
      if (!cur) return;
      const baseMessages = turnsToCountMessages(cur.turns);
      if (draft.trim()) {
        baseMessages.push({ role: "user", content: draft });
      }
      try {
        const est = await countTokens(api, {
          messages: baseMessages,
          provider: providerOverride ?? cur.meta.provider,
          conv_id: convId,
          system: cur.meta.system ?? "",
        });
        store.getState().setTokenEstimate(convId, est);
      } catch {
        // tokens endpoint optional; don't surface
      }
    },
    [api, store],
  );

  /**
   * Truncate the conversation to *before* the given turn, optionally appending
   * an edited user message, and optionally regenerating via SSE.
   *
   * Caller contract — turn must already carry a finalized keepCount (true for
   * any turn from a settled stream or fresh hydrate). For a turn whose stream
   * is still in flight, abort + wait first.
   */
  const rewindBeforeTurn = useCallback(
    async (
      convId: string,
      turn: ChatTurn,
      opts: {
        editedUserContent?: string | null;
        regenerate?: boolean;
        provider?: string | null;
        maxTurns?: number;
      } = {},
    ) => {
      const cur = store.getState().conversations[convId];
      if (!cur) throw new Error(`Conversation ${convId} not loaded`);
      if (cur.streaming) {
        // Mirror runCompact: best-effort cooperative cancel + fallback fetch abort
        if (cur.activeRequestId) {
          await abortStream(api, cur.activeRequestId).catch(() => {});
        }
        cur.abortController?.abort();
        await new Promise<void>((r) => setTimeout(r, 50));
      }

      // turn.keepCount is the row count INCLUDING this turn. Rewind before it
      // means we drop this turn and everything after — keep_count = (this
      // turn's keepCount) - (this turn's row contribution).
      const thisTurnRows =
        turn.role === "user"
          ? 1
          : 1 + (turn.toolCalls.some((tc) => tc.result !== undefined) ? 1 : 0);
      const totalForThisTurn = turn.keepCount;
      if (typeof totalForThisTurn !== "number") {
        throw new Error(
          "Cannot rewind: turn lacks keepCount (re-hydrate the conversation first)",
        );
      }
      const keepCount = totalForThisTurn - thisTurnRows;
      if (keepCount < 0) {
        throw new Error(`Computed keep_count=${keepCount} is invalid`);
      }

      const regenerate = opts.regenerate ?? true;
      const provider = opts.provider ?? cur.meta.provider ?? null;
      const maxTurns = opts.maxTurns ?? 12;
      const editedUserContent = opts.editedUserContent ?? null;

      // Optimistic UI: drop replaced turns BEFORE the SSE starts so we don't
      // briefly show stale + new turns side-by-side. If regenerating, also
      // append placeholder user + streaming-assistant turns now.
      store.getState().truncateTurnsTo(convId, keepCount);

      if (!regenerate) {
        await apiRewind({
          api,
          convId,
          keepCount,
          editedUserContent,
          regenerate: false,
        });
        // Re-hydrate from server to pick up appended user msg & meta updates.
        const detail = await getConversation(api, convId);
        const { messages, ...meta } = detail;
        store.getState().hydrateConversation(meta as ConversationMeta, messages);
        return;
      }

      const assistantTurn: ChatTurn = {
        id: newTurnId(),
        role: "assistant",
        text: "",
        thinking: "",
        toolCalls: [],
        isStreaming: true,
      };
      const ac = new AbortController();

      if (editedUserContent !== null) {
        const userTurn: ChatTurn = {
          id: newTurnId(),
          role: "user",
          text: editedUserContent,
          thinking: "",
          toolCalls: [],
          isStreaming: false,
        };
        store.getState().beginStream(convId, ac, userTurn, assistantTurn);
      } else {
        // "Regenerate from this assistant turn" — server replays the existing
        // prior user message, so we just append the streaming assistant turn.
        useConversationStore.setState((s) => {
          const snap = s.conversations[convId];
          if (!snap) return s;
          const turns = recomputeKeepCounts([...snap.turns, assistantTurn]);
          return {
            conversations: {
              ...s.conversations,
              [convId]: {
                ...snap,
                streaming: true,
                activeRequestId: null,
                abortController: ac,
                turns,
              },
            },
          };
        });
      }

      try {
        await apiRewind({
          api,
          convId,
          keepCount,
          editedUserContent,
          regenerate: true,
          provider,
          maxTurns,
          signal: ac.signal,
          onEvent: (ev) => store.getState().applyStreamEvent(convId, ev),
        });
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        if (!msg.toLowerCase().includes("abort")) {
          store.getState().recordError(convId, msg);
        }
      } finally {
        store.getState().endStream(convId);
      }
    },
    [api, store],
  );

  const editAndResend = useCallback(
    (
      convId: string,
      turn: ChatTurn,
      newText: string,
      opts: { provider?: string | null; maxTurns?: number } = {},
    ) => {
      if (turn.role !== "user") {
        throw new Error("editAndResend requires a user turn");
      }
      return rewindBeforeTurn(convId, turn, {
        editedUserContent: newText,
        regenerate: true,
        provider: opts.provider,
        maxTurns: opts.maxTurns,
      });
    },
    [rewindBeforeTurn],
  );

  const regenerateFrom = useCallback(
    (
      convId: string,
      turn: ChatTurn,
      opts: { provider?: string | null; maxTurns?: number } = {},
    ) => {
      if (turn.role !== "assistant") {
        throw new Error("regenerateFrom requires an assistant turn");
      }
      return rewindBeforeTurn(convId, turn, {
        editedUserContent: null,
        regenerate: true,
        provider: opts.provider,
        maxTurns: opts.maxTurns,
      });
    },
    [rewindBeforeTurn],
  );

  const runCompact = useCallback(
    async (
      convId: string,
      opts: { keepRecent?: number; provider?: string | null; maxTokens?: number } = {},
    ): Promise<CompactResult> => {
      const cur = store.getState().conversations[convId];
      if (cur?.streaming) {
        // Don't compact mid-stream — server holds an exclusive flock and
        // the user's next reply would race the rewrite. Abort first.
        await abortStream(api, cur.activeRequestId ?? "").catch(() => {});
        cur.abortController?.abort();
        await new Promise<void>((r) => setTimeout(r, 50));
      }
      const result = await compactConversation(api, convId, opts);
      // Re-hydrate the conv so the UI reflects the rewritten log.
      const detail = await getConversation(api, convId);
      const { messages, ...meta } = detail;
      store.getState().hydrateConversation(meta as ConversationMeta, messages);
      // Drop any stale token estimate
      store.getState().setTokenEstimate(convId, null);
      return result;
    },
    [api, store],
  );

  return {
    api,
    refreshList,
    ensureHydrated,
    newConversation,
    switchTo,
    renameConversation,
    deleteConversation: deleteConversationAction,
    sendMessage,
    abortActive,
    stopAndSend,
    uploadFile,
    removeFile,
    refreshTokenEstimate,
    runCompact,
    editAndResend,
    regenerateFrom,
  };
}
