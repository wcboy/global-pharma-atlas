/**
 * Verifies the keepCount accounting on ChatTurn[] matches the on-disk row
 * boundaries that chat_server persists to messages.jsonl.
 *
 * Row-count contract (mirror of chat_server._chat_stream):
 *   - user turn         → 1 row
 *   - assistant turn    → 1 row + (1 row iff any toolCall has a result)
 *
 * If this test breaks, the rewind /keep_count semantics will silently shift
 * — a regenerate would either lose the user's last question or leave a
 * dangling tool_result row in jsonl.
 */
import { describe, expect, it } from "vitest";

import { messagesToTurns, recomputeKeepCounts } from "../store";
import type { ChatMessage, ChatTurn } from "../types";

function userTurn(text: string, partial?: Partial<ChatTurn>): ChatTurn {
  return {
    id: `u_${text}`,
    role: "user",
    text,
    thinking: "",
    toolCalls: [],
    isStreaming: false,
    ...partial,
  };
}

function asstTurn(
  text: string,
  toolCalls: ChatTurn["toolCalls"] = [],
  partial?: Partial<ChatTurn>,
): ChatTurn {
  return {
    id: `a_${text}`,
    role: "assistant",
    text,
    thinking: "",
    toolCalls,
    isStreaming: false,
    ...partial,
  };
}

describe("recomputeKeepCounts", () => {
  it("counts a plain user→assistant exchange as 2 rows", () => {
    const turns = recomputeKeepCounts([userTurn("hi"), asstTurn("hello")]);
    expect(turns[0].keepCount).toBe(1);
    expect(turns[1].keepCount).toBe(2);
  });

  it("adds +1 row for an assistant turn that completed a tool call", () => {
    const t = recomputeKeepCounts([
      userTurn("search the web"),
      asstTurn("here's a search", [
        {
          id: "tc1",
          name: "web_search",
          input: {},
          startedAt: 0,
          endedAt: 1,
          result: { status: "success", output: "ok" },
        },
      ]),
    ]);
    expect(t[0].keepCount).toBe(1);
    // user(1) + assistant(1) + tool_result(1) = 3
    expect(t[1].keepCount).toBe(3);
  });

  it("does not count uncompleted tool calls (result is undefined)", () => {
    const t = recomputeKeepCounts([
      userTurn("hi"),
      asstTurn("calling…", [
        { id: "tc1", name: "x", input: {}, startedAt: 0 },
      ]),
    ]);
    expect(t[1].keepCount).toBe(2);
  });

  it("accumulates correctly across multi-tool-loop conversations", () => {
    const t = recomputeKeepCounts([
      userTurn("plan a trip"),
      asstTurn("step 1", [
        {
          id: "tc1",
          name: "search",
          input: {},
          startedAt: 0,
          endedAt: 1,
          result: { status: "success", output: "x" },
        },
      ]),
      asstTurn("step 2 final"),
    ]);
    // user(1) + asst+tool(2) + asst(1) = 4
    expect(t[0].keepCount).toBe(1);
    expect(t[1].keepCount).toBe(3);
    expect(t[2].keepCount).toBe(4);
  });
});

describe("messagesToTurns + keepCount", () => {
  it("rebuilds keepCount from a persisted JSONL replay (string user content)", () => {
    const msgs: ChatMessage[] = [
      { role: "user", content: "ping" },
      { role: "assistant", content: "pong" },
    ];
    const turns = messagesToTurns(msgs);
    expect(turns).toHaveLength(2);
    expect(turns[0].keepCount).toBe(1);
    expect(turns[1].keepCount).toBe(2);
  });

  it("folds tool_result rows into the prior assistant turn and counts them", () => {
    const msgs: ChatMessage[] = [
      { role: "user", content: "search" },
      {
        role: "assistant",
        content: [
          { type: "text", text: "calling tool" },
          { type: "tool_use", id: "tc1", name: "web_search", input: {} },
        ],
      },
      {
        role: "user",
        content: [{ type: "tool_result", tool_use_id: "tc1", content: "{}" }],
      },
      { role: "assistant", content: "synthesised answer" },
    ];
    const turns = messagesToTurns(msgs);
    // The tool_result row folds into the assistant turn; UI sees 3 turns.
    expect(turns).toHaveLength(3);
    expect(turns[0].role).toBe("user");
    expect(turns[1].role).toBe("assistant");
    expect(turns[2].role).toBe("assistant");

    expect(turns[0].keepCount).toBe(1); // user
    expect(turns[1].keepCount).toBe(3); // assistant + tool_result row
    expect(turns[2].keepCount).toBe(4); // final assistant
  });
});
