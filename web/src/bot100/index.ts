/**
 * BOT100 frontend public API (merged into BOT003/web 2026-05-02).
 *
 * Mounted in App.tsx when activeModule === "agents":
 *
 *   import { AgentsPanel } from "./bot100";
 *
 * The panel talks to BOT100's chat server (default http://localhost:8100),
 * driven by the apiBaseUrl prop. Override at runtime via VITE_BOT100_API_URL.
 */
export { AgentsPanel } from "./AgentsPanel";

export type {
  ChatMessage,
  ChatStreamEvent,
  ChatTurn,
  ContentBlock,
  ExpertInfo,
  HealthSnapshot,
  ProviderInfo,
  SystemPromptLayer,
  SystemPromptPreview,
  ToolExecutionResult,
  ToolInfo,
} from "./types";

export {
  fetchExperts,
  fetchHealth,
  fetchProviders,
  fetchSystemPromptPreview,
  fetchTools,
  sendChat,
} from "./api";
export type { Bot100Api, SendChatOptions } from "./api";
