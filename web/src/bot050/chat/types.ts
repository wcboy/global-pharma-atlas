/**
 * TypeScript mirror of backend agent SSE event types.
 *
 * Wire format (each event arrives as one SSE frame):
 *   event: <type>\ndata: {"type": <type>, ...payload}\n\n
 *
 * The backend emits these in order during one agent turn:
 *   user_message_persisted -> [iteration -> (thinking* | text*) ->
 *     (tool_call_started -> tool_call_completed)*]* -> done | error
 *
 * `text` and `thinking` events fire many times (once per token chunk);
 * the UI must accumulate them into the in-flight assistant message.
 */

export type ContentBlock =
  | { type: "text"; text: string }
  | {
      type: "image";
      source: { type: "base64"; media_type: string; data: string };
    }
  | { type: "tool_use"; id: string; name: string; input: Record<string, unknown> }
  | {
      type: "tool_result";
      tool_use_id: string;
      content: string;
      is_error?: boolean;
    };

export interface AgentSessionRead {
  id: string;
  scene_id: string;
  title: string | null;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  /** Input tokens reported by the gateway on the most recent turn —
   * that IS the current context size, since GLM re-sends full history.
   * SET (not summed) per turn. */
  last_turn_input_tokens: number;
  /** Cumulative output tokens this session has produced (truly
   * additive, useful for billing). */
  cumulative_output_tokens: number;
  /** Total context window the model supports (1M for GLM-5.1). The
   * chat panel uses this as the denominator for the usage pill. */
  context_window_tokens: number;
  /** Soft threshold (input tokens) at which the chat panel paints the
   * context-usage indicator red. Defaults to 81.5% of the window. */
  compact_threshold_tokens: number;
}

export interface AgentMessageRead {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: ContentBlock[];
  ts: string;
}

export interface AgentSessionDetail {
  session: AgentSessionRead;
  messages: AgentMessageRead[];
}

export interface CitationPayload {
  doc_id: string;
  snippet: string;
  offset_start?: number | null;
  offset_end?: number | null;
  note?: string | null;
}

/**
 * Draft payload shapes — what the backend sends in `draft_*_added/updated`
 * events. The shapes mirror the write-tool helpers in
 * `backend/src/bot050/agents/tools/write.py` (_entity_payload etc.).
 */
export interface DraftEntityPayload {
  id: string;
  label: string;
  node_kind: string;
  actor_type: string;
  secondary_actor_types?: string[];
  description_short: string | null;
  aliases: string[];
  attributes: Record<string, unknown>;
  tags: string[];
  citations?: CitationPayload[];
  /** Slice H.2 — IDs of more-specific child entities nested under this one. */
  sub_entity_ids?: string[];
  draft_session_id: string | null;
  draft_replaces_id: string | null;
  draft_pending_delete: boolean;
}

export interface DraftRelationPayload {
  id: string;
  label: string;
  interaction_type: string;
  direction: string;
  src_id: string;
  src_label: string;
  dst_id: string;
  dst_label: string;
  scene_ids: string[];
  description_short: string | null;
  attributes: Record<string, unknown>;
  tags: string[];
  citations?: CitationPayload[];
  draft_session_id: string | null;
  draft_replaces_id: string | null;
  draft_pending_delete: boolean;
}

export interface DraftGroupPayload {
  id: string;
  label: string;
  semantic_type: string;
  member_node_ids: string[];
  scene_ids: string[];
  description: string | null;
  draft_session_id: string | null;
  draft_replaces_id: string | null;
  draft_pending_delete: boolean;
}

export interface DraftIssuePayload {
  id: string;
  label: string;
  severity: string;
  status: string;
  description: string | null;
  anchored_entity_ids: string[];
  anchored_relation_ids: string[];
  source_doc_ids?: string[];
  resolution_notes: string | null;
  scene_id: string;
  attributes?: Record<string, unknown>;
  tags?: string[];
  citations?: CitationPayload[];
  draft_session_id: string | null;
  draft_replaces_id: string | null;
  draft_pending_delete: boolean;
}

export interface DraftSolutionPayload {
  id: string;
  issue_id: string;
  label: string;
  description: string | null;
  status: string;
  source_doc_ids?: string[];
  citations?: CitationPayload[];
  attributes?: Record<string, unknown>;
  tags?: string[];
  draft_session_id: string | null;
  draft_replaces_id: string | null;
  draft_pending_delete: boolean;
}

/**
 * Draft-mutation events emitted by write tools (Phase B). The `*_added`
 * and `*_updated` variants carry the full row payload so the canvas can
 * apply changes locally without a follow-up GET (see Q3=b in
 * AGENT_HANDOFF.md). The `*_deleted` variant carries just the id — the
 * id refers to the ORIGINAL committed row when a tombstone is created,
 * or to the draft row's own id when a pure-add is dropped.
 */
export type AgentDraftEvent =
  | ({ type: "draft_entity_added" } & DraftEntityPayload)
  | ({ type: "draft_entity_updated" } & DraftEntityPayload)
  | { type: "draft_entity_deleted"; id: string }
  | ({ type: "draft_relation_added" } & DraftRelationPayload)
  | ({ type: "draft_relation_updated" } & DraftRelationPayload)
  | { type: "draft_relation_deleted"; id: string }
  | ({ type: "draft_group_added" } & DraftGroupPayload)
  | ({ type: "draft_group_updated" } & DraftGroupPayload)
  | { type: "draft_group_deleted"; id: string }
  | ({ type: "draft_issue_added" } & DraftIssuePayload)
  | ({ type: "draft_issue_updated" } & DraftIssuePayload)
  | ({ type: "draft_solution_added" } & DraftSolutionPayload)
  | ({ type: "draft_solution_updated" } & DraftSolutionPayload)
  | { type: "draft_solution_deleted"; id: string };

/** SSE event union — every shape the backend's runner emits. */
export type AgentTurnEvent =
  | { type: "user_message_persisted"; id: string; content: ContentBlock[] }
  | { type: "iteration"; n: number; max: number }
  | { type: "thinking"; text: string }
  | { type: "text"; text: string }
  | {
      type: "tool_call_started";
      tool_use_id: string;
      tool_name: string;
      input: Record<string, unknown>;
    }
  | { type: "tool_call_completed"; tool_use_id: string; result: unknown }
  | { type: "tool_call_failed"; tool_use_id: string; error: string }
  | {
      type: "assistant_message_persisted";
      id: string;
      content: ContentBlock[];
    }
  | { type: "max_iterations_reached"; n: number }
  | { type: "phase"; phase: string; progress: number }
  | {
      type: "done";
      stop_reason?: string;
      summary?: string;
      draft_events?: number;
      draft_counts?: {
        entities: number;
        relations: number;
        groups: number;
        issues: number;
        solutions: number;
      };
      operation_count?: number;
      warnings?: string[];
      /** Codex extraction stages that hit an error and were skipped. */
      failed_stages?: string[];
      progress?: number;
    }
  | {
      /** A single Codex extraction stage failed but the pipeline kept
       * running; downstream stages still execute, and the stage is
       * surfaced in done.failed_stages too. */
      type: "stage_failed";
      stage: string;
      phase: string;
      message: string;
    }
  | { type: "error"; message: string }
  | {
      type: "recoverable_error";
      message: string;
      phase: string;
      assistant_message_id: string;
    }
  | { type: "compact_started"; messages_to_summarize: number }
  | {
      type: "compact_complete";
      summary: string;
      superseded_count: number;
      summary_message_id: string;
    }
  | { type: "compact_failed"; error: string }
  // Migration 0032 dedup pipeline — emitted by upsert_issue / upsert_solution
  // when the canonical resolver matches an existing row instead of inserting.
  // The canvas does NOT add a new node; it flashes the existing card so the
  // user can see what was reused.
  | {
      type: "draft_issue_matched";
      issue_id: string;
      label: string;
      similarity: number;
      reason: string;
    }
  | {
      type: "draft_solution_matched";
      solution_id: string;
      issue_id: string;
      label: string;
      similarity: number;
      reason: string;
    }
  // Grounding gate rejection (solution↔issue cosine < 0.6). No row was
  // written; the agent must retry with a different issue_id or rewritten
  // solution. We surface a warning toast so the user knows the agent's
  // last write was blocked, not silently dropped.
  | {
      type: "draft_solution_rejected_grounding";
      issue_id: string;
      issue_label: string;
      solution_label: string;
      score: number | null;
      reason: string;
    }
  | AgentDraftEvent;

export interface AgentDraftCounts {
  entities: number;
  relations: number;
  groups: number;
  issues: number;
  solutions: number;
  total: number;
}

export interface AgentCommitTableSummary {
  added: number;
  replaced: number;
  deleted: number;
}

export interface AgentCommitResponse {
  entities: AgentCommitTableSummary;
  relations: AgentCommitTableSummary;
  groups: AgentCommitTableSummary;
  issues: AgentCommitTableSummary;
  solutions: AgentCommitTableSummary;
  total: number;
}

export interface AgentDiscardResponse {
  entities: number;
  relations: number;
  groups: number;
  issues: number;
  solutions: number;
  total: number;
}

/** GET /api/agent/models — one row per pickable (provider, model) pair. */
export interface AgentModelOption {
  provider: string;
  model: string;
  label: string;
  description: string | null;
  is_default: boolean;
  disabled: boolean;
  disabled_reason: string | null;
}

export interface AgentModelsResponse {
  options: AgentModelOption[];
}
