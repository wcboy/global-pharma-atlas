import { describe, expect, it } from "vitest";
import type { Entity, Group, Relation } from "../../store";
import {
  buildContainmentEdges,
  buildFlowEdges,
  buildFlowNodes,
  buildGroupOverlayBounds,
} from "../graphElements";

function entity(id: string, label: string, actorType = "government"): Entity {
  return {
    id,
    label,
    node_kind: "actor",
    actor_type: actorType,
    description_short: null,
    aliases: [],
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Entity;
}

function relation(id: string, src: string, dst: string, type = "money_flow"): Relation {
  return {
    id,
    src_id: src,
    dst_id: dst,
    scene_ids: ["sc_1"],
    label: "pays",
    interaction_type: type,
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
    label: "Payment chain",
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

describe("buildFlowNodes", () => {
  it("maps entities to policy React Flow nodes", () => {
    const nodes = buildFlowNodes([entity("ent_a", "Payer", "payer")]);

    expect(nodes).toHaveLength(1);
    expect(nodes[0]).toMatchObject({
      id: "ent_a",
      type: "policy",
      position: { x: 0, y: 0 },
    });
    expect(nodes[0].data.entity.label).toBe("Payer");
  });
});

describe("buildFlowEdges", () => {
  it("maps relations and drops edges whose endpoints are missing", () => {
    const edges = buildFlowEdges(
      [relation("rel_a", "ent_a", "ent_b"), relation("rel_b", "missing", "ent_b")],
      new Set(["ent_a", "ent_b"]),
    );

    expect(edges).toHaveLength(1);
    expect(edges[0]).toMatchObject({
      id: "rel_a",
      source: "ent_a",
      target: "ent_b",
      type: "policy",
    });
  });
});

describe("buildGroupOverlayBounds", () => {
  it("creates padded bounds around member node positions", () => {
    const nodes = buildFlowNodes([entity("ent_a", "A"), entity("ent_b", "B")]);
    const overlays = buildGroupOverlayBounds([group("grp_a", ["ent_a", "ent_b"])], nodes);

    expect(overlays).toHaveLength(1);
    expect(overlays[0].group.id).toBe("grp_a");
    expect(overlays[0].memberCount).toBe(2);
    expect(overlays[0].x).toBeLessThan(0);
    expect(overlays[0].width).toBeGreaterThan(0);
  });

  it("skips groups with fewer than one visible member", () => {
    const overlays = buildGroupOverlayBounds([group("grp_a", ["missing"])], []);

    expect(overlays).toEqual([]);
  });
});

describe("buildContainmentEdges", () => {
  it("produces a containment-typed React Flow edge per (parent, child)", () => {
    const edges = buildContainmentEdges([
      { parent: "ent_p", child: "ent_c1" },
      { parent: "ent_p", child: "ent_c2" },
    ]);

    expect(edges).toHaveLength(2);
    expect(edges[0].type).toBe("containment");
    expect(edges[0].source).toBe("ent_p");
    expect(edges[0].target).toBe("ent_c1");
    expect(edges[0].id).toBe("contain__ent_p__ent_c1");
  });
});
