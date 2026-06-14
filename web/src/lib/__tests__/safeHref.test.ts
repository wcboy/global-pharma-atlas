import { describe, expect, it } from "vitest";
import { isSafeHref, sanitizeHref } from "../safeHref";

describe("safeHref", () => {
  it("allows http(s) and mailto", () => {
    expect(isSafeHref("https://example.com/x")).toBe(true);
    expect(isSafeHref("http://localhost:5173")).toBe(true);
    expect(isSafeHref("mailto:user@example.com")).toBe(true);
  });

  it("allows hash and root-relative paths", () => {
    expect(isSafeHref("#section")).toBe(true);
    expect(isSafeHref("/dashboard")).toBe(true);
  });

  it("blocks dangerous schemes", () => {
    expect(isSafeHref("javascript:alert(1)")).toBe(false);
    expect(isSafeHref("data:text/html,<script>")).toBe(false);
    expect(isSafeHref("vbscript:msgbox(1)")).toBe(false);
    expect(isSafeHref("file:///etc/passwd")).toBe(false);
  });

  it("sanitizeHref returns undefined for blocked targets", () => {
    expect(sanitizeHref("javascript:void(0)")).toBeUndefined();
    expect(sanitizeHref("https://ok.test")).toBe("https://ok.test");
  });
});
