import { describe, expect, it } from "vitest";
import type { DraftSolutionPayload } from "../../chat/types";
import type { Issue } from "../../store/types";
import { mergeIssueSolutions } from "../issueSolutions";

function baseIssue(overrides: Partial<Issue> = {}): Issue {
  return {
    id: "iss_1",
    scene_id: "sc_1",
    label: "L",
    severity: "medium",
    status: "open",
    description: null,
    anchored_entity_ids: [],
    anchored_relation_ids: [],
    source_doc_ids: [],
    source_refs: [],
    resolution_notes: null,
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    solutions: [
      {
        id: "sol_c",
        issue_id: "iss_1",
        label: "已入库",
        description: "x",
        status: "proposed",
        source_doc_ids: [],
        source_refs: [],
        created_via: "manual",
        attributes: {},
        tags: [],
        extra: {},
        citations: [],
        schema_version: 1,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
      },
    ],
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  } as Issue;
}

describe("mergeIssueSolutions", () => {
  it("appends draft rows for the same issue", () => {
    const draft: DraftSolutionPayload = {
      id: "sol_d",
      issue_id: "iss_1",
      label: "草案",
      description: "d",
      status: "proposed",
      draft_session_id: "s1",
      draft_replaces_id: null,
      draft_pending_delete: false,
    };
    const merged = mergeIssueSolutions(
      baseIssue(),
      new Map([["sol_d", draft]]),
      new Set(),
      new Set(),
    );
    expect(merged.map((x) => x.id)).toEqual(["sol_c", "sol_d"]);
  });

  it("excludes tombstoned and replaced committed solutions", () => {
    const merged = mergeIssueSolutions(baseIssue(), new Map(), new Set(["sol_c"]), new Set());
    expect(merged).toHaveLength(0);
  });
});
