import type { ExpertInfo } from "../types";

export type SlashEntryKind = "expert" | "ui";

export interface SlashEntry {
  kind: SlashEntryKind;
  command: string;
  label: string;
  description: string;
  badge?: string;
}

/**
 * Build the merged list of slash entries (experts + UI commands), then
 * filter+rank by the user's typed query.
 */
export function buildSlashEntries(
  experts: ExpertInfo[],
  query: string,
): SlashEntry[] {
  const expertEntries: SlashEntry[] = experts.map((e) => ({
    kind: "expert" as const,
    command: e.slash_command,
    label: e.expert_id,
    description: e.description || "(no description)",
    badge: e.requires_pre_create ? "pre-create" : undefined,
  }));

  const uiEntries: SlashEntry[] = [
    {
      kind: "ui",
      command: "/clear",
      label: "Clear chat",
      description: "Wipe the current conversation thread (UI-only, server has no memory).",
    },
  ];

  const all = [...expertEntries, ...uiEntries];
  const q = query.trim().toLowerCase();
  if (!q) return all;

  type Scored = { entry: SlashEntry; score: number };
  const scored: Scored[] = [];
  for (const entry of all) {
    const cmd = entry.command.toLowerCase().replace(/^\//, "");
    let score = -1;
    if (cmd === q) score = 100;
    else if (cmd.startsWith(q)) score = 50;
    else if (cmd.includes(q)) score = 20;
    else if (entry.description.toLowerCase().includes(q)) score = 5;
    if (score >= 0) scored.push({ entry, score });
  }
  scored.sort((a, b) => b.score - a.score);
  return scored.map((s) => s.entry);
}
