import { describe, expect, it } from "vitest";
import {
  ACTOR_LABEL_CN,
  ACTOR_VISUAL,
  NODE_KIND_LABEL_CN,
  actorVisualFor,
  nodeVisualFor,
  themeMutedFillFor,
  themeTintFor,
} from "../visuals";

describe("ACTOR_VISUAL — Slice J additions", () => {
  it.each(["platform", "association", "charity", "instrument"])(
    "%s has a color and an icon",
    (key) => {
      const v = ACTOR_VISUAL[key];
      expect(v).toBeDefined();
      expect(v.color).toMatch(/^#[0-9a-f]{6}$/i);
      expect(v.icon).toBeDefined();
    },
  );

  it("Slice J labels are present in Chinese", () => {
    expect(ACTOR_LABEL_CN.platform).toBe("数字平台");
    expect(ACTOR_LABEL_CN.association).toBe("行业协会");
    expect(ACTOR_LABEL_CN.charity).toBe("慈善公益");
    expect(ACTOR_LABEL_CN.instrument).toBe("政策工具");
  });

  it("falls back to 'other' visuals for unknown actor types", () => {
    expect(actorVisualFor("nonexistent")).toBe(ACTOR_VISUAL.other);
  });

  it("Slice J colors are pairwise distinct from existing types", () => {
    const newColors = new Set([
      ACTOR_VISUAL.platform.color,
      ACTOR_VISUAL.association.color,
      ACTOR_VISUAL.charity.color,
      ACTOR_VISUAL.instrument.color,
    ]);
    const existing = ["government", "payer", "provider", "supplier", "patient", "intermediary", "other"];
    for (const k of existing) {
      expect(newColors.has(ACTOR_VISUAL[k].color)).toBe(false);
    }
  });
});

describe("nodeVisualFor — NodeKind branching", () => {
  it("instrument node_kind returns the instrument visual regardless of actor_type", () => {
    expect(nodeVisualFor("instrument", "other")).toBe(ACTOR_VISUAL.instrument);
    expect(nodeVisualFor("instrument", "government")).toBe(ACTOR_VISUAL.instrument);
  });

  it("platform node_kind returns the platform visual", () => {
    expect(nodeVisualFor("platform", "other")).toBe(ACTOR_VISUAL.platform);
  });

  it("actor node_kind delegates to actorVisualFor(actor_type)", () => {
    expect(nodeVisualFor("actor", "provider")).toBe(ACTOR_VISUAL.provider);
    expect(nodeVisualFor(undefined, "patient")).toBe(ACTOR_VISUAL.patient);
  });

  it("NODE_KIND_LABEL_CN covers all three kinds", () => {
    expect(NODE_KIND_LABEL_CN.actor).toBe("主体");
    expect(NODE_KIND_LABEL_CN.instrument).toBe("政策工具");
    expect(NODE_KIND_LABEL_CN.platform).toBe("数字平台");
  });
});

describe("themeTintFor", () => {
  it("turns actor hex colors into translucent rgba fills", () => {
    expect(themeTintFor("#059669", 0.1)).toBe("rgba(5, 150, 105, 0.1)");
  });
});

describe("themeMutedFillFor", () => {
  it("returns an opaque muted theme fill for parent cards", () => {
    const fill = themeMutedFillFor("#059669");

    expect(fill).toMatch(/^rgb\(\d+, \d+, \d+\)$/);
    expect(fill).not.toContain("rgba");
    expect(fill).not.toBe("#059669");
  });
});
