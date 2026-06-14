import { describe, expect, it } from "vitest";
import type { Entity } from "../../store/types";
import { topLeftFromNodeGraphCenter } from "../nodeGraphGeometry";
import {
  buildParentSectorSpecs,
  parentSectorCenterFromNodes,
  sectorPathFromProjector,
} from "../parentSectorGeometry";
import type { PolicyNodeData } from "../types";

const ISO = "2026-01-01T00:00:00Z";

function entity(id: string, actorType: Entity["actor_type"] = "government"): Entity {
  return {
    id,
    label: id,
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
    created_at: ISO,
    updated_at: ISO,
  };
}

function node(id: string, center: { x: number; y: number }, actorType?: Entity["actor_type"]) {
  return {
    id,
    position: topLeftFromNodeGraphCenter(center),
    data: { entity: entity(id, actorType) } as PolicyNodeData,
  };
}

describe("parentSectorGeometry", () => {
  it("keeps the circle center fixed from the original node set", () => {
    const center = parentSectorCenterFromNodes([
      node("a", { x: -20, y: 0 }),
      node("b", { x: 20, y: 0 }),
    ]);

    expect(center).toEqual({ x: 0, y: 0 });
  });

  it("builds clockwise parent-to-farthest-child sector specs", () => {
    const specs = buildParentSectorSpecs(
      [
        node("parent", { x: 10, y: 0 }, "government"),
        node("child_near", { x: 0, y: 10 }, "payer"),
        node("child_far", { x: -20, y: 0 }, "payer"),
      ],
      [
        { parent: "parent", child: "child_near" },
        { parent: "parent", child: "child_far" },
      ],
      { x: 0, y: 0 },
    );

    expect(specs).toHaveLength(1);
    expect(specs[0]!.parentId).toBe("parent");
    expect(specs[0]!.startAngle).toBeCloseTo(0, 5);
    expect(specs[0]!.endAngle).toBeCloseTo(Math.PI, 5);
    expect(specs[0]!.radius).toBeCloseTo(20, 5);
    expect(specs[0]!.fill).toBe("rgba(147, 51, 234, 0.16)");
  });

  it("updates sector coverage when a child is dragged farther clockwise", () => {
    const before = buildParentSectorSpecs(
      [
        node("parent", { x: 10, y: 0 }),
        node("child", { x: 0, y: 10 }),
      ],
      [{ parent: "parent", child: "child" }],
      { x: 0, y: 0 },
    )[0]!;
    const after = buildParentSectorSpecs(
      [
        node("parent", { x: 10, y: 0 }),
        node("child", { x: -30, y: 0 }),
      ],
      [{ parent: "parent", child: "child" }],
      { x: 0, y: 0 },
    )[0]!;

    expect(after.endAngle).toBeGreaterThan(before.endAngle);
    expect(after.radius).toBeGreaterThan(before.radius);
  });

  it("projects sector paths through the supplied viewport projector", () => {
    const path = sectorPathFromProjector(
      {
        center: { x: 0, y: 0 },
        radius: 10,
        startAngle: 0,
        endAngle: Math.PI / 2,
      },
      (point) => ({ x: point.x + 100, y: point.y + 200 }),
    );

    expect(path).toContain("M 100 200 L 110 200");
    expect(path).toContain("100 210");
    expect(path.endsWith("Z")).toBe(true);
  });
});
