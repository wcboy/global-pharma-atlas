import Graph from "graphology";
import { describe, expect, it } from "vitest";
import { paddedGraphBBoxForFit } from "../sigmaCameraFit";

describe("paddedGraphBBoxForFit", () => {
  it("expands extent by at least PADDING_MIN on each side for a tiny graph", () => {
    const g = new Graph();
    g.addNode("a", { x: 100, y: 200, label: "a", size: 1, color: "#000" });
    g.addNode("b", { x: 100, y: 200, label: "b", size: 1, color: "#000" });
    const box = paddedGraphBBoxForFit(g);
    expect(box.x[1] - box.x[0]).toBeGreaterThanOrEqual(48 * 2);
    expect(box.y[1] - box.y[0]).toBeGreaterThanOrEqual(48 * 2);
  });

  it("includes all node coordinates with positive padding for a spread layout", () => {
    const g = new Graph();
    g.addNode("a", { x: 0, y: 0, label: "a", size: 1, color: "#000" });
    g.addNode("b", { x: 1000, y: 500, label: "b", size: 1, color: "#000" });
    const box = paddedGraphBBoxForFit(g);
    expect(box.x[0]).toBeLessThanOrEqual(0);
    expect(box.x[1]).toBeGreaterThanOrEqual(1000);
    expect(box.y[0]).toBeLessThanOrEqual(0);
    expect(box.y[1]).toBeGreaterThanOrEqual(500);
  });
});
