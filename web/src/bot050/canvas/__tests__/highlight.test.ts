import { describe, expect, it } from "vitest";
import type { Group, Issue, Relation } from "../../store";
import { computeHighlightSets } from "../highlight";

function relation(id: string, src: string, dst: string): Relation {
  return {
    id,
    src_id: src,
    dst_id: dst,
    scene_ids: ["sc_1"],
    label: "x",
    interaction_type: "money_flow",
    direction: "directed",
    description_short: null,
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Relation;
}

function group(id: string, members: string[]): Group {
  return {
    id,
    label: "G",
    member_node_ids: members,
    scene_ids: ["sc_1"],
    description: null,
    semantic_type: "process",
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Group;
}

function issue(id: string, entities: string[], relations: string[]): Issue {
  return {
    id,
    scene_id: "sc_1",
    label: "Issue",
    severity: "medium",
    status: "open",
    description: null,
    anchored_entity_ids: entities,
    anchored_relation_ids: relations,
    source_doc_ids: [],
    resolution_notes: null,
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Issue;
}

describe("computeHighlightSets", () => {
  const rels = [
    relation("r_ab", "a", "b"),
    relation("r_bc", "b", "c"),
    relation("r_cd", "c", "d"),
    relation("r_da", "d", "a"),
  ];

  it("default state: all edges dimmed, no nodes dimmed", () => {
    const r = computeHighlightSets({ type: null, id: null }, rels, []);
    expect(r.nodes).toBeNull();
    expect(r.edges).toEqual(new Set());
  });

  it("entity selection includes self and first-level neighbors only", () => {
    const r = computeHighlightSets({ type: "entity", id: "b" }, rels, []);
    expect(r.nodes).toEqual(new Set(["a", "b", "c"]));
    expect(r.edges).toEqual(new Set(["r_ab", "r_bc"]));
  });

  it("entity selection excludes 2-hop neighbors", () => {
    const r = computeHighlightSets({ type: "entity", id: "a" }, rels, []);
    // a's direct neighbors: b (a->b), d (d->a). NOT c.
    expect(r.nodes).toEqual(new Set(["a", "b", "d"]));
    expect(r.edges).toEqual(new Set(["r_ab", "r_da"]));
  });

  it("relation selection highlights both endpoints + the edge", () => {
    const r = computeHighlightSets({ type: "relation", id: "r_bc" }, rels, []);
    expect(r.nodes).toEqual(new Set(["b", "c"]));
    expect(r.edges).toEqual(new Set(["r_bc"]));
  });

  it("relation selection with unknown id falls back to default-style empty edges", () => {
    const r = computeHighlightSets({ type: "relation", id: "nope" }, rels, []);
    expect(r.nodes).toBeNull();
    expect(r.edges).toEqual(new Set());
  });

  it("group selection highlights members + internal edges only", () => {
    const g = group("g_x", ["a", "b", "c"]);
    const r = computeHighlightSets({ type: "group", id: "g_x" }, rels, [g]);
    expect(r.nodes).toEqual(new Set(["a", "b", "c"]));
    // r_ab and r_bc are internal; r_cd crosses out (d is not member);
    // r_da crosses in.
    expect(r.edges).toEqual(new Set(["r_ab", "r_bc"]));
  });

  it("group selection skips edges crossing the boundary", () => {
    const g = group("g_y", ["a", "b"]);
    const r = computeHighlightSets({ type: "group", id: "g_y" }, rels, [g]);
    expect(r.edges).toEqual(new Set(["r_ab"]));
  });

  it("issue selection highlights anchored nodes, anchored relations, and internal relations", () => {
    const issues = new Map([
      ["iss_1", issue("iss_1", ["a", "b"], ["r_cd"])],
    ]);
    const r = computeHighlightSets({ type: "issue", id: "iss_1" }, rels, [], issues);
    expect(r.nodes).toEqual(new Set(["a", "b", "c", "d"]));
    expect(r.edges).toEqual(new Set(["r_ab", "r_cd"]));
  });
});
