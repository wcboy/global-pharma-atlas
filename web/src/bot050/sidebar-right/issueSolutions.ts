import type { DraftSolutionPayload } from "../chat/types";
import type { Issue } from "../store/types";
import type { components } from "../types/api";

type SolutionRead = components["schemas"]["SolutionRead"];

export function draftPayloadToSolutionRead(d: DraftSolutionPayload): SolutionRead {
  const ts = new Date().toISOString();
  return {
    id: d.id,
    issue_id: d.issue_id,
    label: d.label,
    description: d.description,
    status: d.status,
    source_doc_ids: d.source_doc_ids ?? [],
    source_refs: Array.from(
      new Set((d.citations ?? []).map((c) => c.doc_id).filter((v): v is string => typeof v === "string")),
    ),
    created_via: "llm_agent",
    attributes: d.attributes ?? {},
    tags: d.tags ?? [],
    extra: {},
    citations: d.citations ?? [],
    schema_version: 1,
    created_at: ts,
    updated_at: ts,
  };
}

/**
 * Committed `issue.solutions` from the API plus in-memory agent draft rows
 * (SSE), minus tombstoned / replaced committed ids.
 */
export function mergeIssueSolutions(
  issue: Issue,
  draftById: ReadonlyMap<string, DraftSolutionPayload>,
  tombstonedSolutionIds: ReadonlySet<string>,
  replacedSolutionIds: ReadonlySet<string>,
): SolutionRead[] {
  const rows: SolutionRead[] = [];
  for (const sol of issue.solutions ?? []) {
    if (tombstonedSolutionIds.has(sol.id)) continue;
    if (replacedSolutionIds.has(sol.id)) continue;
    rows.push(sol);
  }
  for (const d of draftById.values()) {
    if (d.issue_id !== issue.id) continue;
    if (d.draft_pending_delete) continue;
    rows.push(draftPayloadToSolutionRead(d));
  }
  return rows;
}
