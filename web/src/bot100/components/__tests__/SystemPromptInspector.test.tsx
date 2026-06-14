/**
 * Smoke tests for SystemPromptInspector — verifies the drawer mounts,
 * fetches the layered preview, and renders each layer name + token count.
 *
 * Backend wire is mocked via vi.mock("../../api"), so this test does not
 * need a live chat_server.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

vi.mock("../../api", () => ({
  fetchSystemPromptPreview: vi.fn(),
}));

import { fetchSystemPromptPreview } from "../../api";
import { SystemPromptInspector } from "../SystemPromptInspector";

describe("SystemPromptInspector", () => {
  beforeEach(() => {
    vi.mocked(fetchSystemPromptPreview).mockClear();
    vi.mocked(fetchSystemPromptPreview).mockResolvedValue({
      builder_version: "1.0.0",
      compact: false,
      disabled: false,
      total_tokens: 4242,
      layers: [
        {
          name: "L0_identity",
          content: "[L0_identity]\nyou are BOT100",
          token_estimate: 100,
        },
        {
          name: "L8_runtime_facts",
          content: "[L8_runtime_facts]\nUTC: ...",
          token_estimate: 42,
        },
      ],
      joined: "[L0_identity]\nyou are BOT100\n\n[L8_runtime_facts]\nUTC: ...",
    });
  });

  it("loads + renders layers when opened", async () => {
    render(
      <SystemPromptInspector
        api={{ baseUrl: "http://x" }}
        experts={[]}
        open={true}
        onClose={() => {}}
      />,
    );
    await waitFor(() => {
      expect(screen.getByText(/4,242 tokens/)).toBeTruthy();
    });
    expect(screen.getByText("L0_identity")).toBeTruthy();
    expect(screen.getByText("L8_runtime_facts")).toBeTruthy();
    expect(fetchSystemPromptPreview).toHaveBeenCalledTimes(1);
  });

  it("does not render when open=false", () => {
    const { container } = render(
      <SystemPromptInspector
        api={{ baseUrl: "http://x" }}
        experts={[]}
        open={false}
        onClose={() => {}}
      />,
    );
    expect(container.innerHTML).toBe("");
    expect(fetchSystemPromptPreview).not.toHaveBeenCalled();
  });

  it("warns when builder is disabled server-side", async () => {
    vi.mocked(fetchSystemPromptPreview).mockResolvedValueOnce({
      builder_version: "1.0.0",
      compact: false,
      disabled: true,
      total_tokens: 0,
      layers: [],
      joined: "",
    });
    render(
      <SystemPromptInspector
        api={{ baseUrl: "http://x" }}
        experts={[]}
        open={true}
        onClose={() => {}}
      />,
    );
    await waitFor(() => {
      expect(screen.getByText(/BOT100_DISABLE_PROMPT_BUILDER/)).toBeTruthy();
    });
  });
});
