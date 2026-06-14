import { describe, expect, it } from "vitest";
import { pointerIndicatesEntityGroupToggle } from "../pointerModifiers";

describe("pointerIndicatesEntityGroupToggle", () => {
  it("is false for TouchEvent", () => {
    const t = new TouchEvent("touchstart", { touches: [], targetTouches: [], changedTouches: [] });
    expect(pointerIndicatesEntityGroupToggle(t)).toBe(false);
  });

  it("reflects shift / meta / ctrl on MouseEvent", () => {
    const plain = new MouseEvent("click");
    expect(pointerIndicatesEntityGroupToggle(plain)).toBe(false);

    expect(pointerIndicatesEntityGroupToggle(new MouseEvent("click", { shiftKey: true }))).toBe(
      true,
    );
    expect(pointerIndicatesEntityGroupToggle(new MouseEvent("click", { metaKey: true }))).toBe(
      true,
    );
    expect(pointerIndicatesEntityGroupToggle(new MouseEvent("click", { ctrlKey: true }))).toBe(
      true,
    );
  });
});
