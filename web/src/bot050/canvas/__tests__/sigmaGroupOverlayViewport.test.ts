import { describe, expect, it } from "vitest";
import type { Group } from "../../store/types";
import { overlayBoundsToViewportBox } from "../sigmaGroupOverlayViewport";
import type { GroupOverlayBounds } from "../types";

describe("overlayBoundsToViewportBox", () => {
  it("maps graph corners through graphToViewport and returns axis-aligned bbox", () => {
    const sigma = {
      graphToViewport: ({ x, y }: { x: number; y: number }) => ({
        x: x * 2,
        y: y * 3,
      }),
    };
    const overlay: GroupOverlayBounds = {
      group: { id: "g1" } as Group,
      x: 0,
      y: 0,
      width: 10,
      height: 5,
      memberCount: 1,
    };
    const box = overlayBoundsToViewportBox(sigma as never, overlay);
    expect(box).toEqual({ left: 0, top: 0, width: 20, height: 15 });
  });
});
