import type { AgentMessageRead } from "./types";

const PLACEHOLDER_TITLES = new Set(["新会话", "默认会话", "新对话"]);

/** True when the session should get an auto-generated title after the first turn. */
export function isPlaceholderSessionTitle(title: string | null | undefined): boolean {
  const t = (title ?? "").trim();
  return t.length === 0 || PLACEHOLDER_TITLES.has(t);
}

/**
 * Build a short title from the first persisted user message (first line,
 * strip attachment appendix).
 */
export function deriveSessionTitleFromMessages(
  messages: readonly AgentMessageRead[],
  maxLen = 48,
): string | null {
  const first = messages.find((m) => m.role === "user");
  if (!first?.content?.length) return null;
  let text = "";
  for (const block of first.content) {
    if (block && typeof block === "object" && "type" in block && block.type === "text") {
      const t = (block as { text?: string }).text;
      if (typeof t === "string") text += t;
    }
  }
  text = text.trim();
  if (!text) return null;
  const att = text.indexOf("\n\n[已附加文件");
  if (att >= 0) text = text.slice(0, att).trim();
  const firstLine = text.split(/\r?\n/)[0]?.trim() ?? "";
  const collapsed = firstLine.replace(/\s+/g, " ").trim();
  if (!collapsed) return null;
  if (collapsed.length <= maxLen) return collapsed;
  return `${collapsed.slice(0, Math.max(1, maxLen - 1))}…`;
}
