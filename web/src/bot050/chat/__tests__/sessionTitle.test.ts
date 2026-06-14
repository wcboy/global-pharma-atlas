import { describe, expect, it } from "vitest";
import { deriveSessionTitleFromMessages, isPlaceholderSessionTitle } from "../sessionTitle";
import type { AgentMessageRead } from "../types";

describe("sessionTitle", () => {
  it("isPlaceholderSessionTitle", () => {
    expect(isPlaceholderSessionTitle(null)).toBe(true);
    expect(isPlaceholderSessionTitle("  ")).toBe(true);
    expect(isPlaceholderSessionTitle("新会话")).toBe(true);
    expect(isPlaceholderSessionTitle("默认会话")).toBe(true);
    expect(isPlaceholderSessionTitle("医保支付改革")).toBe(false);
  });

  it("deriveSessionTitleFromMessages uses first user text", () => {
    const messages: AgentMessageRead[] = [
      {
        id: "u1",
        session_id: "s",
        role: "user",
        content: [{ type: "text", text: "  惠民保续保难题  \n第二行" }],
        ts: "2026-01-01T00:00:00Z",
      },
      {
        id: "a1",
        session_id: "s",
        role: "assistant",
        content: [{ type: "text", text: "ok" }],
        ts: "2026-01-01T00:00:01Z",
      },
    ];
    expect(deriveSessionTitleFromMessages(messages)).toBe("惠民保续保难题");
  });

  it("deriveSessionTitleFromMessages strips attachment appendix", () => {
    const messages: AgentMessageRead[] = [
      {
        id: "u1",
        session_id: "s",
        role: "user",
        content: [
          {
            type: "text",
            text: "请抽取\n\n[已附加文件 (1:\n- x.pdf (id=1, 2.0 KB)]",
          },
        ],
        ts: "2026-01-01T00:00:00Z",
      },
    ];
    expect(deriveSessionTitleFromMessages(messages)).toBe("请抽取");
  });
});
