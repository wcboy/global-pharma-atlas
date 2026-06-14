/**
 * BOT100 chat API client — REST + SSE.
 *
 * Endpoints (all rooted at apiBaseUrl, default http://localhost:8100):
 *   GET  /api/bot100/health     liveness + active provider
 *   GET  /api/bot100/providers  drives provider picker
 *   GET  /api/bot100/tools      drives tool sidebar
 *   POST /api/bot100/chat       SSE stream of the agentic tool-use loop
 *
 * The chat endpoint uses POST so EventSource is unusable — we hand-roll
 * a minimal SSE parser over fetch + ReadableStream.
 */

import type {
  ChatMessage,
  ChatStreamEvent,
  ConvFileMeta,
  ConversationDetail,
  ConversationMeta,
  ExpertInfo,
  HealthSnapshot,
  ProviderInfo,
  SystemPromptPreview,
  TokenEstimate,
  ToolInfo,
} from "./types";

export interface Bot100Api {
  baseUrl: string;
}

const json = { "Content-Type": "application/json" };

export async function fetchHealth(api: Bot100Api): Promise<HealthSnapshot> {
  const r = await fetch(`${api.baseUrl}/api/bot100/health`);
  if (!r.ok) throw new Error(`health failed: ${r.status}`);
  return (await r.json()) as HealthSnapshot;
}

export async function fetchProviders(api: Bot100Api): Promise<ProviderInfo[]> {
  const r = await fetch(`${api.baseUrl}/api/bot100/providers`);
  if (!r.ok) throw new Error(`providers failed: ${r.status}`);
  return (await r.json()) as ProviderInfo[];
}

export async function fetchTools(api: Bot100Api): Promise<ToolInfo[]> {
  const r = await fetch(`${api.baseUrl}/api/bot100/tools`);
  if (!r.ok) throw new Error(`tools failed: ${r.status}`);
  return (await r.json()) as ToolInfo[];
}

export async function fetchExperts(api: Bot100Api): Promise<ExpertInfo[]> {
  const r = await fetch(`${api.baseUrl}/api/bot100/experts`);
  if (!r.ok) throw new Error(`experts failed: ${r.status}`);
  return (await r.json()) as ExpertInfo[];
}

export interface SendChatOptions {
  api: Bot100Api;
  provider?: string | null;
  messages: ChatMessage[];
  maxTurns?: number;
  system?: string;
  signal?: AbortSignal;
  onEvent: (ev: ChatStreamEvent) => void;
}

/**
 * POST a chat request and consume the SSE stream.
 *
 * SSE frame parsing — the server emits `data: {...}\n\n` per event. We
 * split incoming chunks on the blank-line delimiter, strip the `data: `
 * prefix, JSON.parse the payload, and forward to `onEvent`.
 */
export async function sendChat(opts: SendChatOptions): Promise<void> {
  const body = JSON.stringify({
    provider: opts.provider ?? null,
    messages: opts.messages,
    max_turns: opts.maxTurns ?? 12,
    system: opts.system ?? "",
  });

  const r = await fetch(`${opts.api.baseUrl}/api/bot100/chat`, {
    method: "POST",
    headers: json,
    body,
    signal: opts.signal,
  });
  await consumeSSE(r, opts);
}

// ── Conversation-aware chat (preferred for new flows) ─────────────────

export interface SendConvChatOptions extends Omit<SendChatOptions, "messages"> {
  convId: string;
  userMessage: string;
  fileIds?: string[];
  extraSystem?: string;
}

export async function sendConvChat(opts: SendConvChatOptions): Promise<void> {
  const body = JSON.stringify({
    user_message: opts.userMessage,
    provider: opts.provider ?? null,
    max_turns: opts.maxTurns ?? 12,
    file_ids: opts.fileIds ?? [],
    extra_system: opts.extraSystem ?? "",
  });
  const r = await fetch(`${opts.api.baseUrl}/api/bot100/conv/${opts.convId}/chat`, {
    method: "POST",
    headers: json,
    body,
    signal: opts.signal,
  });
  await consumeSSE(r, opts);
}

// ── Rewind / edit-and-resend ──────────────────────────────────────────

export interface RewindOptions extends Omit<SendChatOptions, "messages" | "onEvent"> {
  convId: string;
  /** Number of leading messages.jsonl rows to retain. Server-authoritative. */
  keepCount: number;
  /** When set, appended as a new user message after truncation. */
  editedUserContent?: string | null;
  fileIds?: string[];
  /** When false, no LLM call — server returns JSON state. */
  regenerate?: boolean;
  extraSystem?: string;
  /** Required only when regenerate !== false. */
  onEvent?: (ev: ChatStreamEvent) => void;
}

/** Truncate + (optional) append + (optional) regenerate. SSE on regenerate. */
export async function rewindConversation(opts: RewindOptions): Promise<void> {
  const body = JSON.stringify({
    keep_count: opts.keepCount,
    edited_user_content: opts.editedUserContent ?? null,
    file_ids: opts.fileIds ?? [],
    regenerate: opts.regenerate ?? true,
    provider: opts.provider ?? null,
    max_turns: opts.maxTurns ?? 12,
    extra_system: opts.extraSystem ?? "",
  });
  const r = await fetch(`${opts.api.baseUrl}/api/bot100/conv/${opts.convId}/rewind`, {
    method: "POST",
    headers: json,
    body,
    signal: opts.signal,
  });
  if (opts.regenerate === false) {
    if (!r.ok) {
      let detail = "";
      try { detail = JSON.stringify(await r.json()); } catch { detail = await r.text(); }
      throw new Error(`rewind failed: ${r.status} ${detail}`);
    }
    return;
  }
  if (!opts.onEvent) {
    throw new Error("rewindConversation: onEvent is required when regenerate=true");
  }
  await consumeSSE(r, { onEvent: opts.onEvent });
}

async function consumeSSE(
  r: Response,
  opts: { onEvent: (ev: ChatStreamEvent) => void },
): Promise<void> {
  if (!r.ok) {
    let detail = "";
    try {
      detail = JSON.stringify(await r.json());
    } catch {
      detail = await r.text();
    }
    throw new Error(`chat failed: ${r.status} ${detail}`);
  }
  if (!r.body) {
    throw new Error("chat: response has no body");
  }

  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    // Split on SSE frame boundary (\n\n); leave any partial trailing frame in buffer.
    let nl;
    while ((nl = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, nl);
      buffer = buffer.slice(nl + 2);
      const dataLine = frame
        .split("\n")
        .find((line) => line.startsWith("data: "));
      if (!dataLine) continue;
      const payload = dataLine.slice(6); // strip "data: "
      try {
        const parsed = JSON.parse(payload) as ChatStreamEvent;
        opts.onEvent(parsed);
      } catch (err) {
        console.warn("BOT100 SSE parse failure:", err, payload);
      }
    }
  }
}

// ── Conversation CRUD ────────────────────────────────────────────────

export async function listConversations(
  api: Bot100Api,
  opts: { limit?: number; search?: string } = {},
): Promise<ConversationMeta[]> {
  const qs = new URLSearchParams();
  if (opts.limit) qs.set("limit", String(opts.limit));
  if (opts.search) qs.set("search", opts.search);
  const url = `${api.baseUrl}/api/bot100/conv${qs.toString() ? `?${qs.toString()}` : ""}`;
  const r = await fetch(url);
  if (!r.ok) throw new Error(`listConversations failed: ${r.status}`);
  return (await r.json()) as ConversationMeta[];
}

export async function createConversation(
  api: Bot100Api,
  init: { title?: string; provider?: string | null; system?: string } = {},
): Promise<ConversationMeta> {
  const r = await fetch(`${api.baseUrl}/api/bot100/conv`, {
    method: "POST",
    headers: json,
    body: JSON.stringify({
      title: init.title ?? "",
      provider: init.provider ?? null,
      system: init.system ?? "",
    }),
  });
  if (!r.ok) throw new Error(`createConversation failed: ${r.status}`);
  return (await r.json()) as ConversationMeta;
}

export async function getConversation(
  api: Bot100Api,
  convId: string,
): Promise<ConversationDetail> {
  const r = await fetch(`${api.baseUrl}/api/bot100/conv/${convId}`);
  if (!r.ok) throw new Error(`getConversation failed: ${r.status}`);
  return (await r.json()) as ConversationDetail;
}

export async function updateConversation(
  api: Bot100Api,
  convId: string,
  patch: { title?: string; provider?: string | null; system?: string },
): Promise<ConversationMeta> {
  const r = await fetch(`${api.baseUrl}/api/bot100/conv/${convId}`, {
    method: "PATCH",
    headers: json,
    body: JSON.stringify(patch),
  });
  if (!r.ok) throw new Error(`updateConversation failed: ${r.status}`);
  return (await r.json()) as ConversationMeta;
}

export async function deleteConversation(api: Bot100Api, convId: string): Promise<void> {
  const r = await fetch(`${api.baseUrl}/api/bot100/conv/${convId}`, { method: "DELETE" });
  if (!r.ok) throw new Error(`deleteConversation failed: ${r.status}`);
}

// ── Files (per-conversation upload) ──────────────────────────────────

export async function uploadFile(
  api: Bot100Api,
  convId: string,
  file: File,
): Promise<ConvFileMeta> {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch(`${api.baseUrl}/api/bot100/conv/${convId}/files`, {
    method: "POST",
    body: fd,
  });
  if (!r.ok) throw new Error(`uploadFile failed: ${r.status}`);
  return (await r.json()) as ConvFileMeta;
}

export async function deleteConvFile(
  api: Bot100Api,
  convId: string,
  fileId: string,
): Promise<void> {
  const r = await fetch(`${api.baseUrl}/api/bot100/conv/${convId}/files/${fileId}`, {
    method: "DELETE",
  });
  if (!r.ok) throw new Error(`deleteConvFile failed: ${r.status}`);
}

// ── System Prompt preview (operator inspector) ──────────────────────

export async function fetchSystemPromptPreview(
  api: Bot100Api,
  args: {
    builder_compact?: boolean;
    slash_expert?: string | null;
    extra_user_system?: string;
    max_turns?: number;
    conv_id?: string | null;
  } = {},
): Promise<SystemPromptPreview> {
  const r = await fetch(`${api.baseUrl}/api/bot100/system-prompt/preview`, {
    method: "POST",
    headers: json,
    body: JSON.stringify({
      builder_compact: args.builder_compact ?? false,
      slash_expert: args.slash_expert ?? null,
      extra_user_system: args.extra_user_system ?? "",
      max_turns: args.max_turns ?? 12,
      conv_id: args.conv_id ?? null,
    }),
  });
  if (!r.ok) throw new Error(`system-prompt/preview failed: ${r.status}`);
  return (await r.json()) as SystemPromptPreview;
}

// ── Abort / Token count ──────────────────────────────────────────────

export async function abortStream(api: Bot100Api, requestId: string): Promise<boolean> {
  const r = await fetch(`${api.baseUrl}/api/bot100/abort/${requestId}`, { method: "POST" });
  if (!r.ok) return false;
  const j = (await r.json()) as { ok: boolean };
  return Boolean(j.ok);
}

export async function countTokens(
  api: Bot100Api,
  args: {
    messages: ChatMessage[];
    provider?: string | null;
    conv_id?: string | null;
    /** When set, overrides server-side conv meta for this estimate only. */
    system?: string;
  },
): Promise<TokenEstimate> {
  const r = await fetch(`${api.baseUrl}/api/bot100/tokens/count`, {
    method: "POST",
    headers: json,
    body: JSON.stringify({
      messages: args.messages,
      provider: args.provider ?? null,
      conv_id: args.conv_id ?? null,
      system: args.system ?? "",
    }),
  });
  if (!r.ok) throw new Error(`countTokens failed: ${r.status}`);
  return (await r.json()) as TokenEstimate;
}

export interface CompactResult {
  ok: boolean;
  status: string;
  output: {
    conv_id: string;
    messages_before: number;
    messages_after: number;
    compacted_turns: number;
    kept_recent: number;
    summary_chars: number;
    checkpoint_id: string | null;
  };
}

export async function compactConversation(
  api: Bot100Api,
  convId: string,
  args: { keepRecent?: number; provider?: string | null; maxTokens?: number } = {},
): Promise<CompactResult> {
  const r = await fetch(`${api.baseUrl}/api/bot100/conv/${convId}/compact`, {
    method: "POST",
    headers: json,
    body: JSON.stringify({
      keep_recent: args.keepRecent ?? 4,
      provider: args.provider ?? null,
      max_tokens: args.maxTokens ?? 1024,
    }),
  });
  if (!r.ok) {
    let detail = "";
    try { detail = JSON.stringify(await r.json()); } catch { detail = await r.text(); }
    throw new Error(`compact failed: ${r.status} ${detail}`);
  }
  return (await r.json()) as CompactResult;
}
