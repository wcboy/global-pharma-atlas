import { describe, expect, it } from "vitest";
import { normalizeCanvasEngine } from "../canvasEngine";

describe("normalizeCanvasEngine", () => {
  it("defaults to sigma when unset; empty/unknown fall back to xyflow", () => {
    expect(normalizeCanvasEngine(undefined)).toBe("sigma");
    expect(normalizeCanvasEngine("")).toBe("xyflow");
  });

  it("accepts explicit xyflow", () => {
    expect(normalizeCanvasEngine("xyflow")).toBe("xyflow");
    expect(normalizeCanvasEngine("XYFLOW")).toBe("xyflow");
  });

  it("accepts sigma case-insensitively", () => {
    expect(normalizeCanvasEngine("sigma")).toBe("sigma");
    expect(normalizeCanvasEngine("SIGMA")).toBe("sigma");
  });

  it("maps unknown values to xyflow", () => {
    expect(normalizeCanvasEngine("cytoscape")).toBe("xyflow");
  });
});
