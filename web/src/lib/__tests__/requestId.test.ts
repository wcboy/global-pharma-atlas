import { afterEach, describe, expect, it } from "vitest";
import { getRequestId, requestIdHeaders } from "../requestId";

describe("requestId", () => {
  afterEach(() => {
    sessionStorage.clear();
  });

  it("returns stable id within session", () => {
    const a = getRequestId();
    const b = getRequestId();
    expect(a).toBe(b);
    expect(a.length).toBeGreaterThan(10);
  });

  it("requestIdHeaders includes X-Request-ID", () => {
    expect(requestIdHeaders()["X-Request-ID"]).toBe(getRequestId());
  });
});
