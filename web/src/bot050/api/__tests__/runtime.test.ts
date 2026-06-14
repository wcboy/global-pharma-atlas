import { describe, expect, it } from "vitest";
import { getApiBaseUrl } from "../runtime";

describe("BOT050 api runtime", () => {
  it("defaults local development calls to IPv4 loopback", () => {
    expect(getApiBaseUrl()).toBe("http://127.0.0.1:8050");
  });
});
