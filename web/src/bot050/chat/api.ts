/**
 * Agent API client — REST + SSE.
 *
 * Endpoints:
 *   POST /api/agent/sessions               create session
 *   GET  /api/agent/sessions               list by scene_id
 *   GET  /api/agent/sessions/{id}          read with history
 *   POST /api/agent/sessions/{id}/turn     SSE stream
 */

import { authHeaders, getApiBaseUrl, jsonAuthHeaders } from "../api/runtime";
import { streamPostSSE } from "../api/sse";
import type { components } from "../types/api";
import type {
  AgentCommitResponse,
  AgentDiscardResponse,
  AgentDraftCounts,
  AgentDraftEvent,
  AgentModelsResponse,
  AgentSessionDetail,
  AgentSessionRead,
  AgentTurnEvent,
} from "./types";

export type AttachmentRead = components["schemas"]["AttachmentRead"];
export type AttachmentList = components["schemas"]["AttachmentList"];
export type SceneMemoryRead = components["schemas"]["SceneMemoryRead"];
export type SceneMemoryList = components["schemas"]["SceneMemoryList"];
export type SceneMemoryCreate = components["schemas"]["SceneMemoryCreate"];

export async function createAgentSession(
  sceneId: string,
  title?: string,
): Promise<AgentSessionRead> {
  const r = await fetch(`${getApiBaseUrl()}/api/agent/sessions`, {
    method: "POST",
    headers: jsonAuthHeaders(),
    body: JSON.stringify({ scene_id: sceneId, title: title ?? null }),
  });
  if (!r.ok) throw new Error(`createAgentSession failed: ${r.status}`);
  return (await r.json()) as AgentSessionRead;
}

export async function listAgentSessions(
  sceneId: string,
): Promise<AgentSessionRead[]> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/agent/sessions?scene_id=${encodeURIComponent(sceneId)}`,
    { headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`listAgentSessions failed: ${r.status}`);
  return (await r.json()) as AgentSessionRead[];
}

export async function getAgentSession(
  sessionId: string,
): Promise<AgentSessionDetail> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/agent/sessions/${encodeURIComponent(sessionId)}`,
    { headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`getAgentSession failed: ${r.status}`);
  return (await r.json()) as AgentSessionDetail;
}

export async function patchAgentSessionTitle(
  sessionId: string,
  title: string,
): Promise<AgentSessionRead> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/agent/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: "PATCH",
      headers: jsonAuthHeaders(),
      body: JSON.stringify({ title }),
    },
  );
  if (!r.ok) throw new Error(`patchAgentSessionTitle failed: ${r.status}`);
  return (await r.json()) as AgentSessionRead;
}

export interface SendTurnOptions {
  sessionId: string;
  text: string;
  attachmentIds?: string[];
  signal?: AbortSignal;
  onEvent: (event: AgentTurnEvent) => void;
  /** Optional per-turn model override. When set, both `provider` and
   * `model` MUST be supplied together (the backend 400s otherwise).
   * When unset, the deployment-level default is used. */
  provider?: string;
  model?: string;
}

export const RESUME_AGENT_TURN_PROMPT =
  "请继续上一轮被中断的回答。优先基于会话中已经完成的工具结果继续收尾；只有现有工具结果不足时才重新调用必要工具。";

export async function sendAgentTurn(opts: SendTurnOptions): Promise<void> {
  const body: Record<string, unknown> = { text: opts.text };
  if (opts.attachmentIds && opts.attachmentIds.length > 0) {
    body.attachment_ids = opts.attachmentIds;
  }
  if (opts.provider && opts.model) {
    body.provider = opts.provider;
    body.model = opts.model;
  }
  let sawTerminalEvent = false;
  await streamPostSSE({
    url: `${getApiBaseUrl()}/api/agent/sessions/${encodeURIComponent(opts.sessionId)}/turn`,
    headers: jsonAuthHeaders(),
    body: JSON.stringify(body),
    signal: opts.signal,
    onEvent: (_eventType, data) => {
      // Backend uses `event:` for SSE event-name AND embeds `type` in
      // the JSON payload. We trust the embedded `type` since it's the
      // discriminator on AgentTurnEvent.
      const event = data as AgentTurnEvent;
      if (
        event.type === "done" ||
        event.type === "error" ||
        event.type === "recoverable_error"
      ) {
        sawTerminalEvent = true;
      }
      opts.onEvent(event);
    },
  });
  if (!sawTerminalEvent) {
    throw new Error("Agent SSE stream ended before a terminal event");
  }
}

export interface SendCodexExtractionOptions {
  sessionId: string;
  attachmentIds: string[];
  instructions?: string;
  signal?: AbortSignal;
  onEvent: (event: AgentTurnEvent) => void;
  provider?: string;
  model?: string;
}

export async function sendCodexExtraction(
  opts: SendCodexExtractionOptions,
): Promise<void> {
  const body: Record<string, unknown> = { attachment_ids: opts.attachmentIds };
  if (opts.instructions?.trim()) {
    body.instructions = opts.instructions.trim();
  }
  if (opts.provider && opts.model) {
    body.provider = opts.provider;
    body.model = opts.model;
  }
  await streamPostSSE({
    url: `${getApiBaseUrl()}/api/agent/sessions/${encodeURIComponent(opts.sessionId)}/codex-extract`,
    headers: jsonAuthHeaders(),
    body: JSON.stringify(body),
    signal: opts.signal,
    onEvent: (_eventType, data) => opts.onEvent(data as AgentTurnEvent),
  });
}

export async function resumeAgentTurn(
  opts: Omit<SendTurnOptions, "text">,
): Promise<void> {
  await sendAgentTurn({
    ...opts,
    text: RESUME_AGENT_TURN_PROMPT,
  });
}

export async function listAgentModels(): Promise<AgentModelsResponse> {
  const r = await fetch(`${getApiBaseUrl()}/api/agent/models`, { headers: authHeaders() });
  if (!r.ok) throw new Error(`listAgentModels failed: ${r.status}`);
  return (await r.json()) as AgentModelsResponse;
}

export async function getAgentDraftCounts(
  sessionId: string,
): Promise<AgentDraftCounts> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/agent/sessions/${encodeURIComponent(sessionId)}/drafts`,
    { headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`getAgentDraftCounts failed: ${r.status}`);
  return (await r.json()) as AgentDraftCounts;
}

/**
 * Fetch every draft row this session owns, shaped as SSE-style events.
 *
 * Used on session bind/page-refresh to rehydrate the canvas: the public
 * REST endpoints filter out drafts (returns committed-only), so without
 * this replay the dashed nodes/edges vanish from view even though the
 * data is still on disk.
 */
export async function getAgentDraftItems(
  sessionId: string,
): Promise<{ events: AgentDraftEvent[] }> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/agent/sessions/${encodeURIComponent(sessionId)}/drafts/items`,
    { headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`getAgentDraftItems failed: ${r.status}`);
  return (await r.json()) as { events: AgentDraftEvent[] };
}

export async function commitAgentDrafts(
  sessionId: string,
): Promise<AgentCommitResponse> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/agent/sessions/${encodeURIComponent(sessionId)}/commit`,
    { method: "POST", headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`commitAgentDrafts failed: ${r.status}`);
  return (await r.json()) as AgentCommitResponse;
}

export async function discardAgentDrafts(
  sessionId: string,
): Promise<AgentDiscardResponse> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/agent/sessions/${encodeURIComponent(sessionId)}/discard`,
    { method: "POST", headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`discardAgentDrafts failed: ${r.status}`);
  return (await r.json()) as AgentDiscardResponse;
}

/**
 * Upload one file as a chat attachment for the active scene.
 *
 * Multipart POST to /api/scenes/{id}/attachments. Browser sets the
 * Content-Type with the boundary automatically when we hand fetch a
 * FormData body — don't override it. Backend returns the persisted row.
 */
export async function uploadAttachment(
  sceneId: string,
  file: File,
  signal?: AbortSignal,
): Promise<AttachmentRead> {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch(
    `${getApiBaseUrl()}/api/scenes/${encodeURIComponent(sceneId)}/attachments`,
    { method: "POST", headers: authHeaders(), body: fd, signal },
  );
  if (!r.ok) {
    let detail = "";
    try {
      detail = JSON.stringify(await r.json());
    } catch {
      detail = await r.text();
    }
    throw new Error(`uploadAttachment failed: ${r.status} ${detail}`);
  }
  return (await r.json()) as AttachmentRead;
}

/**
 * Build the browser-facing GET URL for downloading an attachment.
 * Used by `FileList` (Slice D) to call `window.open(url)`.
 */
export function attachmentDownloadUrl(
  sceneId: string,
  attachmentId: string,
): string {
  return `${getApiBaseUrl()}/api/scenes/${encodeURIComponent(sceneId)}/attachments/${encodeURIComponent(attachmentId)}`;
}

/** Authenticated download for JWT mode (plain URLs omit Authorization). */
export async function fetchAttachmentBlob(
  sceneId: string,
  attachmentId: string,
): Promise<Blob> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/scenes/${encodeURIComponent(sceneId)}/attachments/${encodeURIComponent(attachmentId)}`,
    { headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`attachment download failed: ${r.status}`);
  return r.blob();
}

export async function fetchAttachmentArrayBuffer(
  sceneId: string,
  attachmentId: string,
): Promise<ArrayBuffer> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/scenes/${encodeURIComponent(sceneId)}/attachments/${encodeURIComponent(attachmentId)}`,
    { headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`attachment download failed: ${r.status}`);
  return r.arrayBuffer();
}

export async function fetchAttachmentText(
  sceneId: string,
  attachmentId: string,
): Promise<string> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/scenes/${encodeURIComponent(sceneId)}/attachments/${encodeURIComponent(attachmentId)}`,
    { headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`attachment download failed: ${r.status}`);
  return r.text();
}

export async function listAttachments(sceneId: string): Promise<AttachmentList> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/scenes/${encodeURIComponent(sceneId)}/attachments`,
    { headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`listAttachments failed: ${r.status}`);
  return (await r.json()) as AttachmentList;
}

export async function deleteAttachment(
  sceneId: string,
  attachmentId: string,
): Promise<void> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/scenes/${encodeURIComponent(sceneId)}/attachments/${encodeURIComponent(attachmentId)}`,
    { method: "DELETE", headers: authHeaders() },
  );
  if (!r.ok && r.status !== 204) {
    throw new Error(`deleteAttachment failed: ${r.status}`);
  }
}

// ---- Scene memory (Phase C Slice C.5) -----------------------------------

export async function listSceneMemory(
  sceneId: string,
): Promise<SceneMemoryList> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/scenes/${encodeURIComponent(sceneId)}/memory`,
    { headers: authHeaders() },
  );
  if (!r.ok) throw new Error(`listSceneMemory failed: ${r.status}`);
  return (await r.json()) as SceneMemoryList;
}

export async function createSceneMemory(
  sceneId: string,
  body: SceneMemoryCreate,
): Promise<SceneMemoryRead> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/scenes/${encodeURIComponent(sceneId)}/memory`,
    {
      method: "POST",
      headers: jsonAuthHeaders(),
      body: JSON.stringify(body),
    },
  );
  if (!r.ok) throw new Error(`createSceneMemory failed: ${r.status}`);
  return (await r.json()) as SceneMemoryRead;
}

export async function deleteSceneMemory(
  sceneId: string,
  memoryId: string,
): Promise<void> {
  const r = await fetch(
    `${getApiBaseUrl()}/api/scenes/${encodeURIComponent(sceneId)}/memory/${encodeURIComponent(memoryId)}`,
    { method: "DELETE", headers: authHeaders() },
  );
  if (!r.ok && r.status !== 204) {
    throw new Error(`deleteSceneMemory failed: ${r.status}`);
  }
}
