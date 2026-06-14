/**
 * chat/api attachment clients — Phase C Slice C.
 *
 * Verifies request shapes for uploadAttachment / listAttachments /
 * deleteAttachment so a backend-route refactor doesn't silently break
 * the chat panel's upload flow.
 */

import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createSceneMemory,
  deleteAttachment,
  deleteSceneMemory,
  listAttachments,
  listSceneMemory,
  resumeAgentTurn,
  sendAgentTurn,
  sendCodexExtraction,
  uploadAttachment,
} from "../api";

const mockFetch = vi.fn();
globalThis.fetch = mockFetch as unknown as typeof fetch;

afterEach(() => {
  mockFetch.mockReset();
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("uploadAttachment", () => {
  it("POSTs multipart FormData with the file appended under 'file'", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse(
        {
          id: "att_1",
          scene_id: "sc_1",
          filename: "note.md",
          mime_type: "text/markdown",
          size_bytes: 11,
          sha256: "x".repeat(64),
          uploaded_at: "2026-04-28T00:00:00Z",
        },
        201,
      ),
    );

    const file = new File(["hello world"], "note.md", { type: "text/markdown" });
    const result = await uploadAttachment("sc_1", file);

    expect(result.id).toBe("att_1");
    const [url, init] = mockFetch.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:8050/api/scenes/sc_1/attachments");
    expect(init.method).toBe("POST");
    expect(init.body).toBeInstanceOf(FormData);
    // Browser sets multipart/form-data with boundary — we must NOT set
    // content-type ourselves. Optional `Authorization` may be present when
    // JWT mode is active (`authHeaders()`).
    const hdrs = init.headers as Record<string, string> | undefined;
    if (hdrs && typeof hdrs === "object") {
      expect(Object.keys(hdrs).map((k) => k.toLowerCase())).not.toContain("content-type");
    }
    const fd = init.body as FormData;
    expect(fd.get("file")).toBe(file);
  });

  it("encodes scene_id with weird characters", async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({}, 201));
    const file = new File(["x"], "x.txt", { type: "text/plain" });
    await uploadAttachment("sc with space", file);
    expect(mockFetch.mock.calls[0][0]).toBe(
      "http://127.0.0.1:8050/api/scenes/sc%20with%20space/attachments",
    );
  });

  it("throws with status code on non-2xx", async () => {
    mockFetch.mockResolvedValueOnce(
      new Response(JSON.stringify({ error: "ATTACHMENT_TOO_LARGE" }), {
        status: 413,
        headers: { "content-type": "application/json" },
      }),
    );
    const file = new File(["x"], "x.txt");
    await expect(uploadAttachment("sc_1", file)).rejects.toThrow(/413/);
  });
});

describe("listAttachments", () => {
  it("GETs the scene-scoped list endpoint", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({ items: [], total: 0, total_bytes: 0 }),
    );
    const result = await listAttachments("sc_1");
    expect(result.total).toBe(0);
    expect(mockFetch.mock.calls[0][0]).toBe(
      "http://127.0.0.1:8050/api/scenes/sc_1/attachments",
    );
  });
});

describe("deleteAttachment", () => {
  it("DELETEs the nested resource", async () => {
    mockFetch.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await deleteAttachment("sc_1", "att_2");
    const [url, init] = mockFetch.mock.calls[0];
    expect(url).toBe(
      "http://127.0.0.1:8050/api/scenes/sc_1/attachments/att_2",
    );
    expect(init.method).toBe("DELETE");
  });

  it("treats 204 as success (not an error)", async () => {
    mockFetch.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(deleteAttachment("sc_1", "att_2")).resolves.toBeUndefined();
  });
});

describe("scene memory clients", () => {
  it("listSceneMemory GETs the memory endpoint", async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({ items: [], total: 0 }));
    const result = await listSceneMemory("sc_1");
    expect(result.total).toBe(0);
    expect(mockFetch.mock.calls[0][0]).toBe(
      "http://127.0.0.1:8050/api/scenes/sc_1/memory",
    );
  });

  it("createSceneMemory POSTs JSON body", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse(
        {
          id: "mem_1",
          scope: "scene",
          scene_id: "sc_1",
          kind: "rule",
          text: "归大颗粒度",
          created_at: "2026-04-28T00:00:00Z",
          updated_at: "2026-04-28T00:00:00Z",
        },
        201,
      ),
    );
    const result = await createSceneMemory("sc_1", {
      text: "归大颗粒度",
      kind: "rule",
    });
    expect(result.id).toBe("mem_1");
    const [, init] = mockFetch.mock.calls[0];
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({
      text: "归大颗粒度",
      kind: "rule",
    });
  });

  it("deleteSceneMemory hits the per-memory path", async () => {
    mockFetch.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await deleteSceneMemory("sc_1", "mem_1");
    expect(mockFetch.mock.calls[0][0]).toBe(
      "http://127.0.0.1:8050/api/scenes/sc_1/memory/mem_1",
    );
    expect(mockFetch.mock.calls[0][1].method).toBe("DELETE");
  });
});

describe("resumeAgentTurn", () => {
  it("posts a compact continuation prompt through the normal turn stream", async () => {
    mockFetch.mockResolvedValueOnce(
      new Response(
        [
          "event: done",
          'data: {"type":"done","stop_reason":"end_turn"}',
          "",
          "",
        ].join("\n"),
        {
          status: 200,
          headers: { "content-type": "text/event-stream" },
        },
      ),
    );

    const events: unknown[] = [];
    await resumeAgentTurn({
      sessionId: "sess_1",
      provider: "mimo",
      model: "mimo-v2.5-pro",
      onEvent: (event) => events.push(event),
    });

    expect(events).toEqual([{ type: "done", stop_reason: "end_turn" }]);
    const [url, init] = mockFetch.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:8050/api/agent/sessions/sess_1/turn");
    expect(init.method).toBe("POST");
    const body = JSON.parse(init.body as string);
    expect(body.provider).toBe("mimo");
    expect(body.model).toBe("mimo-v2.5-pro");
    expect(body.text).toContain("继续");
    expect(body.text).not.toContain("how many?");
  });
});

describe("sendAgentTurn attachments", () => {
  it("posts pending attachment ids with the normal assistant turn", async () => {
    mockFetch.mockResolvedValueOnce(
      new Response('event: done\ndata: {"type":"done","stop_reason":"end_turn"}\n\n', {
        status: 200,
        headers: { "content-type": "text/event-stream" },
      }),
    );

    await sendAgentTurn({
      sessionId: "sess_1",
      text: "看图",
      attachmentIds: ["att_img"],
      onEvent: () => {},
    });

    expect(mockFetch.mock.calls[0][0]).toBe(
      "http://127.0.0.1:8050/api/agent/sessions/sess_1/turn",
    );
    expect(mockFetch.mock.calls[0][1]?.body).toBe(
      JSON.stringify({ text: "看图", attachment_ids: ["att_img"] }),
    );
  });
});

describe("sendCodexExtraction", () => {
  it("posts attachment ids to the codex extraction endpoint", async () => {
    mockFetch.mockResolvedValueOnce(
      new Response('event: done\ndata: {"type":"done"}\n\n', {
        status: 200,
        headers: { "content-type": "text/event-stream" },
      }),
    );
    const events: unknown[] = [];

    await sendCodexExtraction({
      sessionId: "sess_1",
      attachmentIds: ["att_1"],
      onEvent: (event) => events.push(event),
    });

    expect(mockFetch.mock.calls[0][0]).toContain(
      "/api/agent/sessions/sess_1/codex-extract",
    );
    expect(mockFetch.mock.calls[0][1]?.body).toBe(
      JSON.stringify({ attachment_ids: ["att_1"] }),
    );
    expect(events).toEqual([{ type: "done" }]);
  });
});

describe("sendAgentTurn terminal events", () => {
  it("rejects when the SSE stream closes before a terminal event", async () => {
    mockFetch.mockResolvedValueOnce(
      new Response(
        [
          "event: text",
          'data: {"type":"text","text":"partial"}',
          "",
          "",
        ].join("\n"),
        {
          status: 200,
          headers: { "content-type": "text/event-stream" },
        },
      ),
    );

    await expect(
      sendAgentTurn({
        sessionId: "sess_1",
        text: "hi",
        onEvent: () => {},
      }),
    ).rejects.toThrow(/terminal event/);
  });
});
