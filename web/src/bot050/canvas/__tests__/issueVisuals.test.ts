import { describe, expect, it } from "vitest";
import type { Issue } from "../../store/types";
import {
  buildIssueAnchorMaps,
  countAnchorsByResolutionNotes,
} from "../issueVisuals";

function mkIssue(partial: Partial<Issue> & Pick<Issue, "id" | "label">): Issue {
  return {
    scene_id: "s1",
    severity: "medium",
    status: "open",
    description: null,
    anchored_entity_ids: ["e1"],
    anchored_relation_ids: [],
    source_doc_ids: [],
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...partial,
  } as Issue;
}

describe("countAnchorsByResolutionNotes", () => {
  it("splits anchors by hasResolutionNotes flag", () => {
    const anchors = [
      { issueId: "a", severity: "low" as const, status: "open" as const, label: "x", hasResolutionNotes: true },
      { issueId: "b", severity: "low" as const, status: "open" as const, label: "y", hasResolutionNotes: true },
      { issueId: "c", severity: "high" as const, status: "open" as const, label: "z", hasResolutionNotes: false },
    ];
    expect(countAnchorsByResolutionNotes(anchors)).toEqual({
      withNotes: 2,
      withoutNotes: 1,
      total: 3,
    });
  });
});

describe("buildIssueAnchorMaps", () => {
  it("sets hasResolutionNotes from issue.resolution_notes or nested solutions", () => {
    const maps = buildIssueAnchorMaps([
      mkIssue({
        id: "i1",
        label: "A",
        resolution_notes: "  next step  ",
        anchored_entity_ids: ["ent_x"],
        anchored_relation_ids: [],
      }),
      mkIssue({
        id: "i2",
        label: "B",
        resolution_notes: null,
        anchored_entity_ids: ["ent_x"],
        anchored_relation_ids: [],
        solutions: [
          {
            id: "sol_1",
            issue_id: "i2",
            label: "试点方案",
            description: "先在双通道药店试点。",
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
      }),
    ]);
    const list = maps.byEntity.get("ent_x")!;
    expect(list).toHaveLength(2);
    expect(list.find((a) => a.issueId === "i1")?.hasResolutionNotes).toBe(true);
    expect(list.find((a) => a.issueId === "i2")?.hasResolutionNotes).toBe(true);
  });
});
