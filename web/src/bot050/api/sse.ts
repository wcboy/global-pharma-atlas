/**
 * POST a body and stream Server-Sent Events back. Browsers' built-in
 * `EventSource` is GET-only, so for endpoints that need a request body
 * (e.g. POST /api/agent/sessions/{id}/turn with a chat prompt) we
 * manually parse the SSE frame protocol off the response body's
 * ReadableStream.
 *
 * `onEvent(event, data)` is invoked for every well-formed `event:`/
 * `data:` frame. Malformed JSON in `data:` is silently dropped — match
 * the leniency of native EventSource. The promise resolves when the
 * server closes the stream; pass an AbortController via `signal` to
 * cancel from the client side.
 */
export interface StreamPostSSEOptions {
  url: string;
  body?: BodyInit;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  onEvent: (event: string, data: unknown) => void;
}

export async function streamPostSSE(opts: StreamPostSSEOptions): Promise<void> {
  const response = await fetch(opts.url, {
    method: "POST",
    body: opts.body,
    headers: opts.headers,
    signal: opts.signal,
  });
  if (!response.ok) {
    throw new Error(`SSE stream failed: HTTP ${response.status}`);
  }
  if (!response.body) {
    throw new Error("SSE stream has no response body");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    while (true) {
      const sep = buffer.indexOf("\n\n");
      if (sep === -1) break;
      const block = buffer.substring(0, sep);
      buffer = buffer.substring(sep + 2);
      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.substring(6).trim();
        else if (line.startsWith("data:")) data += line.substring(5).trimStart();
      }
      if (data) {
        try {
          opts.onEvent(event, JSON.parse(data));
        } catch {
          // skip malformed frames (matches EventSource leniency)
        }
      }
    }
  }
}
