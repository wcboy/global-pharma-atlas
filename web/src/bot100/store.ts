/**
 * BOT100 conversation store — Zustand-managed multi-session state.
 *
 * Each conversation owns its own slice (messages + streaming flag +
 * AbortController + token estimate + pending file uploads). Switching
 * conversations re-renders against a different slice — old streams keep
 * accumulating into their own slice in the background, so on switch-back
 * you see the conversation either complete or still streaming with no work
 * lost.
 *
 * The store does NOT own network logic — `useConversationActions` (in
 * hooks.ts) handles the fetch/SSE round-trips and pushes updates here.
 */
import { create } from "zustand";
import type {
  ChatMessage,
  ChatStreamEvent,
  ChatTurn,
  ContentBlock,
  ConvFileMeta,
  ConversationMeta,
  TokenEstimate,
} from "./types";

export interface ConversationState {
  meta: ConversationMeta;
  /** UI-shaped turn array — built from JSONL replay + live stream deltas. */
  turns: ChatTurn[];
  streaming: boolean;
  /** Backend request_id of the in-flight stream (null when idle). */
  activeRequestId: string | null;
  /** AbortController for the fetch — abort() unwinds the read loop. */
  abortController: AbortController | null;
  /** File IDs to attach on next send. */
  pendingFileIds: string[];
  /** Local input draft (preserved across session switches). */
  inputDraft: string;
  /** Latest token estimate (driven by /api/bot100/tokens/count). */
  tokenEstimate: TokenEstimate | null;
}

interface Store {
  activeConvId: string | null;
  conversations: Record<string, ConversationState>;
  list: ConversationMeta[];

  // ── Selectors / list management ──
  setList(list: ConversationMeta[]): void;
  upsertMeta(meta: ConversationMeta): void;
  removeFromList(convId: string): void;

  // ── Active session ──
  setActive(convId: string | null): void;

  // ── Hydration ──
  hydrateConversation(meta: ConversationMeta, messages: ChatMessage[]): void;

  // ── Input + files ──
  setInputDraft(convId: string, draft: string): void;
  attachFile(convId: string, file: ConvFileMeta): void;
  removePendingFile(convId: string, fileId: string): void;
  clearPendingFiles(convId: string): void;

  // ── Token estimate ──
  setTokenEstimate(convId: string, est: TokenEstimate | null): void;

  // ── Streaming lifecycle ──
  beginStream(
    convId: string,
    abortController: AbortController,
    userTurn: ChatTurn,
    assistantTurn: ChatTurn,
  ): void;
  applyStreamEvent(convId: string, ev: ChatStreamEvent): void;
  endStream(convId: string): void;
  recordError(convId: string, message: string): void;

  /**
   * Drop turns at or after the given keepCount boundary, optimistically.
   * Used by rewind flows BEFORE the SSE stream of the regenerated reply
   * starts, so the UI doesn't briefly show stale turns alongside new ones.
   */
  truncateTurnsTo(convId: string, keepCount: number): void;
}

function newTurnId(): string {
  return `t_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

/**
 * Walk turns left-to-right and assign turn.keepCount = number of jsonl rows
 * that this turn (inclusive) accounts for.
 *
 * Row-count rule (mirrors chat_server.py persistence boundaries):
 *   - user turn:        +1 row  (the user message itself)
 *   - assistant turn:   +1 row  (the assistant message),
 *                       +1 row  iff any toolCall finished — a follow-up
 *                               user-role tool_result row was appended.
 *
 * Mutates turns in place; returns the same array for chainability.
 */
export function recomputeKeepCounts(turns: ChatTurn[]): ChatTurn[] {
  let count = 0;
  for (const t of turns) {
    if (t.role === "user") {
      count += 1;
    } else {
      count += 1;
      if (t.toolCalls.some((tc) => tc.result !== undefined)) {
        count += 1;
      }
    }
    t.keepCount = count;
  }
  return turns;
}

/**
 * Convert backend message log to UI ChatTurn[].
 *
 * tool_result blocks are stored under user-role messages on the wire, but
 * the UI renders them folded into the prior assistant turn's tool cards
 * (matches what AgentsPanel showed pre-refactor).
 */
export function messagesToTurns(messages: ChatMessage[]): ChatTurn[] {
  const turns: ChatTurn[] = [];
  for (const m of messages) {
    if (m.role === "user") {
      if (typeof m.content === "string") {
        turns.push({
          id: newTurnId(),
          role: "user",
          text: m.content,
          thinking: "",
          toolCalls: [],
          isStreaming: false,
        });
        continue;
      }
      if (Array.isArray(m.content)) {
        const toolResults = m.content.filter(
          (b): b is Extract<ContentBlock, { type: "tool_result" }> =>
            (b as ContentBlock).type === "tool_result",
        );
        if (toolResults.length > 0) {
          // Fold into prior assistant turn
          const lastAssistIdx = [...turns]
            .map((t, i) => ({ t, i }))
            .reverse()
            .find(({ t }) => t.role === "assistant")?.i;
          if (lastAssistIdx !== undefined) {
            const lastAssist = turns[lastAssistIdx];
            const calls = [...lastAssist.toolCalls];
            for (const tr of toolResults) {
              const idx = calls.findIndex((tc) => tc.id === tr.tool_use_id);
              if (idx !== -1) {
                calls[idx] = {
                  ...calls[idx],
                  result: { status: "success", output: tr.content },
                  endedAt: calls[idx].startedAt,
                };
              }
            }
            turns[lastAssistIdx] = { ...lastAssist, toolCalls: calls };
          }
          continue;
        }
        // Mixed text blocks (file inline + user text)
        const text = m.content
          .filter((b): b is Extract<ContentBlock, { type: "text" }> =>
            (b as ContentBlock).type === "text",
          )
          .map((b) => b.text)
          .join("\n");
        if (text) {
          turns.push({
            id: newTurnId(),
            role: "user",
            text,
            thinking: "",
            toolCalls: [],
            isStreaming: false,
          });
        }
      }
      continue;
    }
    if (m.role === "assistant") {
      let text = "";
      const toolCalls: ChatTurn["toolCalls"] = [];
      if (typeof m.content === "string") {
        text = m.content;
      } else if (Array.isArray(m.content)) {
        for (const block of m.content as ContentBlock[]) {
          if (block.type === "text") text += block.text;
          else if (block.type === "tool_use") {
            toolCalls.push({
              id: block.id,
              name: block.name,
              input: block.input,
              startedAt: Date.now(),
            });
          }
        }
      }
      turns.push({
        id: newTurnId(),
        role: "assistant",
        text,
        thinking: "",
        toolCalls,
        isStreaming: false,
      });
    }
  }
  return recomputeKeepCounts(turns);
}

const emptyState = (
  meta: ConversationMeta,
  turns: ChatTurn[] = [],
): ConversationState => ({
  meta,
  turns,
  streaming: false,
  activeRequestId: null,
  abortController: null,
  pendingFileIds: [],
  inputDraft: "",
  tokenEstimate: null,
});

export const useConversationStore = create<Store>((set) => ({
  activeConvId: null,
  conversations: {},
  list: [],

  setList: (list) => set({ list }),

  upsertMeta: (meta) =>
    set((s) => {
      const idx = s.list.findIndex((m) => m.conv_id === meta.conv_id);
      const list = idx === -1 ? [meta, ...s.list] : s.list.map((m) =>
        m.conv_id === meta.conv_id ? meta : m,
      );
      const conv = s.conversations[meta.conv_id];
      const conversations = conv
        ? { ...s.conversations, [meta.conv_id]: { ...conv, meta } }
        : s.conversations;
      return { list, conversations };
    }),

  removeFromList: (convId) =>
    set((s) => {
      const list = s.list.filter((m) => m.conv_id !== convId);
      const conversations = { ...s.conversations };
      delete conversations[convId];
      const activeConvId = s.activeConvId === convId ? null : s.activeConvId;
      return { list, conversations, activeConvId };
    }),

  setActive: (convId) => set({ activeConvId: convId }),

  hydrateConversation: (meta, messages) =>
    set((s) => ({
      conversations: {
        ...s.conversations,
        [meta.conv_id]: emptyState(meta, messagesToTurns(messages)),
      },
    })),

  setInputDraft: (convId, draft) =>
    set((s) => {
      const cur = s.conversations[convId];
      if (!cur) return s;
      return {
        conversations: {
          ...s.conversations,
          [convId]: { ...cur, inputDraft: draft },
        },
      };
    }),

  attachFile: (convId, file) =>
    set((s) => {
      const cur = s.conversations[convId];
      if (!cur) return s;
      const meta = {
        ...cur.meta,
        files: [...cur.meta.files.filter((f) => f.file_id !== file.file_id), file],
      };
      const pendingFileIds = cur.pendingFileIds.includes(file.file_id)
        ? cur.pendingFileIds
        : [...cur.pendingFileIds, file.file_id];
      return {
        conversations: {
          ...s.conversations,
          [convId]: { ...cur, meta, pendingFileIds },
        },
      };
    }),

  removePendingFile: (convId, fileId) =>
    set((s) => {
      const cur = s.conversations[convId];
      if (!cur) return s;
      return {
        conversations: {
          ...s.conversations,
          [convId]: {
            ...cur,
            pendingFileIds: cur.pendingFileIds.filter((x) => x !== fileId),
          },
        },
      };
    }),

  clearPendingFiles: (convId) =>
    set((s) => {
      const cur = s.conversations[convId];
      if (!cur) return s;
      return {
        conversations: {
          ...s.conversations,
          [convId]: { ...cur, pendingFileIds: [] },
        },
      };
    }),

  setTokenEstimate: (convId, est) =>
    set((s) => {
      const cur = s.conversations[convId];
      if (!cur) return s;
      return {
        conversations: {
          ...s.conversations,
          [convId]: { ...cur, tokenEstimate: est },
        },
      };
    }),

  beginStream: (convId, abortController, userTurn, assistantTurn) =>
    set((s) => {
      const cur = s.conversations[convId];
      if (!cur) return s;
      const turns = recomputeKeepCounts([...cur.turns, userTurn, assistantTurn]);
      return {
        conversations: {
          ...s.conversations,
          [convId]: {
            ...cur,
            streaming: true,
            activeRequestId: null,
            abortController,
            turns,
            inputDraft: "",
            pendingFileIds: [],
          },
        },
      };
    }),

  applyStreamEvent: (convId, ev) =>
    set((s) => {
      const cur = s.conversations[convId];
      if (!cur) return s;
      const turns = [...cur.turns];
      const i = turns.length - 1;
      if (i < 0 || turns[i].role !== "assistant") return s;
      const t = { ...turns[i], toolCalls: [...turns[i].toolCalls] };
      let activeRequestId = cur.activeRequestId;
      let nextMeta = cur.meta;

      switch (ev.type) {
        case "start":
          activeRequestId = ev.request_id;
          break;
        case "slash_hint":
          t.routedExpert = {
            expertId: ev.expert_id,
            description: ev.description,
            requiresPreCreate: ev.requires_pre_create,
            source: ev.source,
            confidence: ev.confidence ?? null,
            matchedKeywords: ev.matched_keywords ?? [],
            isExplicit: ev.is_explicit ?? ev.source === "slash",
          };
          break;
        case "text_delta":
          t.text += ev.text;
          break;
        case "thinking_delta":
          t.thinking += ev.text;
          break;
        case "tool_call":
          t.toolCalls.push({
            id: ev.id,
            name: ev.name,
            input: ev.input,
            startedAt: Date.now(),
          });
          break;
        case "tool_execution_start": {
          const idx = t.toolCalls.findIndex((tc) => tc.id === ev.id);
          if (idx === -1) {
            t.toolCalls.push({
              id: ev.id,
              name: ev.name,
              input: ev.input,
              startedAt: Date.now(),
            });
          }
          break;
        }
        case "tool_execution_end": {
          const idx = t.toolCalls.findIndex((tc) => tc.id === ev.id);
          if (idx !== -1) {
            t.toolCalls[idx] = {
              ...t.toolCalls[idx],
              result: ev.result,
              endedAt: Date.now(),
            };
          }
          break;
        }
        case "usage":
          if (typeof ev.input_tokens === "number") {
            nextMeta = { ...cur.meta, total_tokens: ev.input_tokens };
          }
          break;
        case "error":
          t.errorMessage = ev.message;
          t.isStreaming = false;
          break;
        case "max_turns_reached":
          t.errorMessage =
            `已达到本轮对话的「模型+工具」最大轮次 (${ev.max_turns})。` +
            `每轮包含一次模型输出及其触发的工具；联网搜索会较快用尽额度。可在发送时提高 maxTurns 或减少重复工具调用。`;
          break;
        case "interrupted":
          t.errorMessage = `已中断${ev.partial_text_length ? ` · 保留 ${ev.partial_text_length} 字符` : ""}`;
          t.isStreaming = false;
          break;
        case "done":
          t.isStreaming = false;
          break;
        default:
          break;
      }
      turns[i] = t;
      // Tool result completion shifts row counts (+1 per assistant turn that
      // just finished its first tool). Recompute on every event so rewind
      // boundaries stay correct mid-stream.
      recomputeKeepCounts(turns);
      return {
        conversations: {
          ...s.conversations,
          [convId]: { ...cur, turns, activeRequestId, meta: nextMeta },
        },
      };
    }),

  endStream: (convId) =>
    set((s) => {
      const cur = s.conversations[convId];
      if (!cur) return s;
      const turns = [...cur.turns];
      const i = turns.length - 1;
      if (i >= 0 && turns[i].isStreaming) {
        turns[i] = { ...turns[i], isStreaming: false };
      }
      recomputeKeepCounts(turns);
      return {
        conversations: {
          ...s.conversations,
          [convId]: {
            ...cur,
            streaming: false,
            activeRequestId: null,
            abortController: null,
            turns,
          },
        },
      };
    }),

  recordError: (convId, message) =>
    set((s) => {
      const cur = s.conversations[convId];
      if (!cur) return s;
      const turns = [...cur.turns];
      const i = turns.length - 1;
      if (i >= 0) {
        turns[i] = { ...turns[i], errorMessage: message, isStreaming: false };
      }
      return {
        conversations: {
          ...s.conversations,
          [convId]: { ...cur, streaming: false, turns },
        },
      };
    }),

  truncateTurnsTo: (convId, keepCount) =>
    set((s) => {
      const cur = s.conversations[convId];
      if (!cur) return s;
      const kept: ChatTurn[] = [];
      for (const t of cur.turns) {
        if ((t.keepCount ?? 0) <= keepCount) {
          kept.push(t);
        } else {
          break;
        }
      }
      return {
        conversations: {
          ...s.conversations,
          [convId]: { ...cur, turns: kept, tokenEstimate: null },
        },
      };
    }),
}));
