/**
 * BOT100 chat — TypeScript mirror of backend SSE event types.
 *
 * Wire format: each event arrives as one SSE frame
 *     data: {"type": <type>, ...payload}\n\n
 *
 * Sequence per chat turn:
 *   start → turn_start → (text_delta | thinking_delta | tool_call)*
 *   → turn_done → [tool_execution_start → tool_execution_end]*
 *   → (next turn_start ...) | done | max_turns_reached | error
 */

export interface ProviderInfo {
  tag: string;
  model: string;
  api_type: "anthropic" | "openai" | string;
  has_key: boolean;
  is_default: boolean;
  is_healthy: boolean;
}

export interface ToolInfo {
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  permission: "auto" | "notify" | "approve" | string;
}

/** Anthropic-style content block (mirrors backend tool-use loop). */
export type ContentBlock =
  | { type: "text"; text: string }
  | { type: "thinking"; text: string }
  | { type: "tool_use"; id: string; name: string; input: Record<string, unknown> }
  | { type: "tool_result"; tool_use_id: string; content: string };

export interface ChatMessage {
  role: "user" | "assistant";
  content: string | ContentBlock[];
}

export interface ChatRequest {
  provider?: string | null;
  messages: ChatMessage[];
  max_turns?: number;
  system?: string;
}

export type ToolExecutionResult = {
  status: "success" | "failed" | "skipped" | string;
  output?: unknown;
  error?: string | null;
  duration_ms?: number;
};

export type ChatStreamEvent =
  | { type: "start"; request_id: string; provider: string | null; conv_id?: string | null }
  | { type: "turn_start"; turn: number; max_turns: number }
  | { type: "text_delta"; text: string }
  | { type: "thinking_delta"; text: string }
  | { type: "tool_call"; id: string; name: string; input: Record<string, unknown> }
  | { type: "turn_done"; turn?: number; provider: string | null }
  | {
      type: "tool_execution_start";
      id: string;
      name: string;
      input: Record<string, unknown>;
    }
  | {
      type: "tool_execution_end";
      id: string;
      name: string;
      result: ToolExecutionResult;
    }
  | { type: "max_turns_reached"; max_turns: number }
  | { type: "done"; request_id: string; provider?: string | null }
  | { type: "error"; message: string }
  | {
      type: "interrupted";
      request_id: string;
      stage: "between_turns" | "mid_stream" | "during_tools";
      partial_text_length?: number;
    }
  | {
      type: "usage";
      request_id: string;
      input_tokens?: number;
      output_tokens?: number;
    }
  | {
      type: "slash_hint";
      expert_id: string;
      description: string;
      requires_pre_create: boolean;
      stripped_text: string;
      source?: "slash" | "intent_router" | string;
      confidence?: number | null;
      matched_keywords?: string[];
      is_explicit?: boolean;
    };

/** ProSpec expert metadata, drives the / slash-command menu. */
export interface ExpertInfo {
  expert_id: string;
  slash_command: string;
  description: string;
  requires_pre_create: boolean;
  trigger_keywords_primary: string[];
}

export interface HealthSnapshot {
  ok: boolean;
  bot100_home: string;
  active_provider: string;
  tool_count: number;
  provider_count: number;
  llm_executor: boolean;
}

/** Server-side file metadata, attached to a conversation. */
export interface ConvFileMeta {
  file_id: string;
  filename: string;
  size: number;
  mime_type: string;
  created_at: string;
}

/** Conversation meta from /api/bot100/conv (matches backend ConversationMeta). */
export interface ConversationMeta {
  conv_id: string;
  title: string;
  provider: string | null;
  system: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  total_tokens: number;
  calibration_ratio: number;
  files: ConvFileMeta[];
}

/** Server response from GET /api/bot100/conv/{cid} — meta + replayed messages. */
export interface ConversationDetail extends ConversationMeta {
  messages: ChatMessage[];
}

/** Token-count snapshot returned by /api/bot100/tokens/count. */
export interface TokenEstimate {
  input_tokens: number;
  context_limit: number;
  percent: number;
  calibration_ratio: number;
  source: "local" | "calibrated";
}

/** One layer of the assembled system prompt (mirrors backend PromptLayer). */
export interface SystemPromptLayer {
  name: string;
  content: string;
  token_estimate: number;
}

/** Response from POST /api/bot100/system-prompt/preview. */
export interface SystemPromptPreview {
  builder_version: string;
  compact: boolean;
  disabled: boolean;
  total_tokens: number;
  layers: SystemPromptLayer[];
  joined: string;
}

/** UI-rendered chat turn — accumulates streaming deltas + tool events. */
export interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  text: string;
  thinking: string;
  toolCalls: Array<{
    id: string;
    name: string;
    input: Record<string, unknown>;
    result?: ToolExecutionResult;
    startedAt: number;
    endedAt?: number;
  }>;
  isStreaming: boolean;
  errorMessage?: string;
  /**
   * Number of leading rows in messages.jsonl that this turn (and all turns
   * before it) account for. Used by /rewind to truncate the on-disk log
   * deterministically. Computed by recomputeKeepCounts(turns) at hydrate time
   * and at endStream — a streaming turn carries the projected value, finalized
   * once the stream settles.
   */
  keepCount?: number;
  /** Set when the backend routed this turn through a specific ProSpec expert. */
  routedExpert?: {
    expertId: string;
    description: string;
    requiresPreCreate: boolean;
    source?: "slash" | "intent_router" | string;
    confidence?: number | null;
    matchedKeywords?: string[];
    isExplicit?: boolean;
  };
}
