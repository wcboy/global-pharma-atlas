/**
 * composeTurnText — Phase C Slice C.
 *
 * Locks down the three branches the user actually relies on:
 *   1. Empty text + attachments → default extraction prompt + file list.
 *   2. Custom text + attachments → custom text + file list appended.
 *   3. Text without attachments → text passes through unchanged.
 *
 * The "extract Q&A as issue+solution" wording in the default prompt is
 * load-bearing per the user's Slice C decision — assert it stays put
 * so a copy-edit doesn't silently strip the interview-transcript
 * semantics.
 */

import { describe, expect, it } from "vitest";

import type { AttachmentRead } from "../api";
import { formatAgentChangeSummary, formatCodexPhase } from "../formatters";
import type { AgentMessageRead } from "../types";
import {
  composeTurnText,
  isRecoverableAssistantMessage,
  selectVisibleToolCalls,
} from "../turnHelpers";

function makeAttachment(overrides: Partial<AttachmentRead> = {}): AttachmentRead {
  return {
    id: "att_1",
    scene_id: "sc_1",
    filename: "note.md",
    mime_type: "text/markdown",
    size_bytes: 1234,
    sha256: "0".repeat(64),
    uploaded_at: "2026-04-28T00:00:00Z",
    ...overrides,
  };
}

describe("composeTurnText", () => {
  it("returns empty string when text and attachments are both empty", () => {
    expect(composeTurnText("", [])).toBe("");
  });

  it("passes text through unchanged when no attachments", () => {
    expect(composeTurnText("有几个支付方？", [])).toBe("有几个支付方？");
  });

  it("uses the default extraction prompt when text is empty + attachments present", () => {
    const out = composeTurnText("", [makeAttachment()]);
    // Read-before-write is load-bearing — agent must see existing
    // entity granularity before extracting (otherwise specific company
    // names leak in instead of role-level groupings).
    expect(out).toContain("query_graph");
    expect(out).toContain("同等颗粒度");
    // Q&A → issue+solution is the user's Slice C explicit ask.
    expect(out).toContain("issue+solution");
  });

  it("uses custom text over default when both provided", () => {
    const out = composeTurnText("总结一下", [makeAttachment()]);
    expect(out).toContain("总结一下");
    expect(out).not.toContain("query_graph");
  });

  it("appends a multiline file manifest with id + size for every attachment", () => {
    const a = makeAttachment({ id: "att_a", filename: "a.pdf", size_bytes: 2048 });
    const b = makeAttachment({ id: "att_b", filename: "b.docx", size_bytes: 5_000_000 });
    const out = composeTurnText("总结", [a, b]);
    expect(out).toContain("[已附加文件 (2):");
    expect(out).toMatch(/a\.pdf \(id=att_a, 2\.0 KB\)/);
    expect(out).toMatch(/b\.docx \(id=att_b, 4\.8 MB\)/);
  });

  it("trims surrounding whitespace before deciding empty", () => {
    const out = composeTurnText("   \n  ", [makeAttachment()]);
    // Whitespace-only text should be treated as empty → default prompt.
    expect(out).toContain("同等颗粒度");
  });
});

describe("selectVisibleToolCalls", () => {
  // The agent can fan out 10+ tool calls per turn. Without a window, the
  // chat bubble grows unbounded and pushes the user's text out of view.
  // We always show the LATEST `max` (= 3 by product spec) and surface
  // an aggregate hint for older ones so nothing feels lost.
  type Tc = { toolUseId: string };
  const calls: Tc[] = Array.from({ length: 7 }, (_, i) => ({ toolUseId: `t${i}` }));

  it("passes through when count <= max", () => {
    const r = selectVisibleToolCalls(calls.slice(0, 3), 3);
    expect(r.visible.map((t) => t.toolUseId)).toEqual(["t0", "t1", "t2"]);
    expect(r.hiddenCount).toBe(0);
  });

  it("keeps only the most recent max and reports hidden count", () => {
    const r = selectVisibleToolCalls(calls, 3);
    expect(r.visible.map((t) => t.toolUseId)).toEqual(["t4", "t5", "t6"]);
    expect(r.hiddenCount).toBe(4);
  });

  it("handles empty list", () => {
    const r = selectVisibleToolCalls([], 3);
    expect(r.visible).toEqual([]);
    expect(r.hiddenCount).toBe(0);
  });
});

describe("formatCodexPhase", () => {
  it("renders readable Codex phase progress", () => {
    expect(formatCodexPhase("running_codex", 45)).toBe("运行本机 Codex 45%");
    expect(formatCodexPhase("extracting_nodes", 35)).toBe("Codex 抽取节点 35%");
  });
});

describe("formatAgentChangeSummary", () => {
  it("shows every draft table instead of only graph nodes and relations", () => {
    expect(
      formatAgentChangeSummary({
        entities: { added: 4, replaced: 0, deleted: 0 },
        relations: { added: 2, replaced: 0, deleted: 0 },
        groups: { added: 0, replaced: 0, deleted: 0 },
        issues: { added: 8, replaced: 0, deleted: 0 },
        solutions: { added: 1, replaced: 0, deleted: 0 },
        total: 15,
      }),
    ).toBe("15 项变更（实体 4、关系 2、问题 8、方案 1）");
  });
});

describe("isRecoverableAssistantMessage", () => {
  function msg(
    role: AgentMessageRead["role"],
    text: string,
  ): AgentMessageRead {
    return {
      id: "msg_1",
      session_id: "sess_1",
      role,
      content: [{ type: "text", text }],
      ts: "2026-05-04T00:00:00Z",
    };
  }

  it("detects backend recovery markers on assistant messages", () => {
    expect(
      isRecoverableAssistantMessage(
        msg("assistant", "工具调用已完成\n\n[可继续生成]"),
      ),
    ).toBe(true);
  });

  it("ignores user messages and normal assistant text", () => {
    expect(isRecoverableAssistantMessage(msg("user", "[可继续生成]"))).toBe(false);
    expect(isRecoverableAssistantMessage(msg("assistant", "正常回答"))).toBe(false);
  });
});
