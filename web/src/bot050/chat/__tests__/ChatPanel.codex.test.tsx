import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect } from "react";
import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import { DeleteConfirmProvider } from "../../components/DeleteConfirmBridge";
import { ChatPanel } from "../ChatPanel";

const apiMocks = vi.hoisted(() => ({
  getAgentDraftItems: vi.fn(async () => ({ events: [] })),
  getAgentSession: vi.fn(async () => ({
    session: {
      id: "sess_1",
      scene_id: "sc_1",
      title: "测试会话",
      settings: {},
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      last_turn_input_tokens: 0,
      cumulative_output_tokens: 0,
      context_window_tokens: 1_000_000,
      compact_threshold_tokens: 815_000,
    },
    messages: [],
  })),
  listAgentModels: vi.fn(async () => ({ options: [] })),
  listAgentSessions: vi.fn(async () => [
    {
      id: "sess_1",
      scene_id: "sc_1",
      title: "测试会话",
      settings: {},
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      last_turn_input_tokens: 0,
      cumulative_output_tokens: 0,
      context_window_tokens: 1_000_000,
      compact_threshold_tokens: 815_000,
    },
  ]),
  listSceneMemory: vi.fn(async () => ({ items: [], total: 0 })),
  sendAgentTurn: vi.fn(async ({ onEvent }) => {
    onEvent({ type: "done", stop_reason: "end_turn" });
  }),
  sendCodexExtraction: vi.fn(async ({ onEvent }) => {
    onEvent({ type: "done", summary: "ok", draft_events: 0 });
  }),
  uploadAttachment: vi.fn(async () => ({
    id: "att_1",
    scene_id: "sc_1",
    filename: "policy.txt",
    mime_type: "text/plain",
    size_bytes: 12,
    sha256: "abc",
    uploaded_at: new Date().toISOString(),
  })),
}));

vi.mock("../api", async (actual) => ({
  ...(await actual<typeof import("../api")>()),
  getAgentDraftItems: apiMocks.getAgentDraftItems,
  getAgentSession: apiMocks.getAgentSession,
  listAgentModels: apiMocks.listAgentModels,
  listAgentSessions: apiMocks.listAgentSessions,
  listSceneMemory: apiMocks.listSceneMemory,
  sendAgentTurn: apiMocks.sendAgentTurn,
  sendCodexExtraction: apiMocks.sendCodexExtraction,
  uploadAttachment: apiMocks.uploadAttachment,
}));

function ActiveSceneProbe() {
  const store = usePolicyGraphStore();
  useEffect(() => {
    store.getState().setActiveScene("sc_1");
  }, [store]);
  return null;
}

function renderChatPanel() {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  return render(
    <ApiProvider client={client}>
      <StoreProvider>
        <DeleteConfirmProvider>
          <ActiveSceneProbe />
          <ChatPanel />
        </DeleteConfirmProvider>
      </StoreProvider>
    </ApiProvider>,
  );
}

describe("ChatPanel Codex extraction", () => {
  it("renders Codex phases and replayed tool calls while extracting", async () => {
    const user = userEvent.setup();
    let resolveExtraction!: () => void;
    apiMocks.sendCodexExtraction.mockImplementationOnce(
      async ({ onEvent }) =>
        new Promise<void>((resolve) => {
          resolveExtraction = resolve;
          onEvent({ type: "phase", phase: "running_codex", progress: 45 });
          onEvent({
            type: "tool_call_started",
            tool_use_id: "codex_1",
            tool_name: "add_entity",
            input: { label: "医保局" },
          });
        }),
    );
    renderChatPanel();

    await user.click(screen.getByRole("button", { name: "图谱助手" }));
    const file = new File(["policy text"], "policy.txt", { type: "text/plain" });
    await user.upload(screen.getByTestId("file-input"), file);
    await user.click(screen.getByRole("button", { name: "Codex 抽取" }));

    expect(await screen.findByText(/运行本机 Codex/)).toBeInTheDocument();
    expect(await screen.findByText("add_entity")).toBeInTheDocument();

    resolveExtraction();
  });

  it("enables Codex extraction after upload and sends attachment ids", async () => {
    const user = userEvent.setup();
    renderChatPanel();

    await user.click(screen.getByRole("button", { name: "图谱助手" }));
    expect(await screen.findByRole("button", { name: "Codex 抽取" })).toBeDisabled();

    const file = new File(["policy text"], "policy.txt", { type: "text/plain" });
    await user.upload(screen.getByTestId("file-input"), file);
    await screen.findByText("policy.txt");
    await user.click(screen.getByRole("button", { name: "Codex 抽取" }));

    await waitFor(() => {
      expect(apiMocks.uploadAttachment).toHaveBeenCalledWith("sc_1", file);
    });
    expect(apiMocks.sendCodexExtraction).toHaveBeenCalledWith(
      expect.objectContaining({
        sessionId: "sess_1",
        attachmentIds: ["att_1"],
      }),
    );
  });

  it("sends pending attachment ids through the normal graph assistant turn", async () => {
    const user = userEvent.setup();
    renderChatPanel();

    await user.click(screen.getByRole("button", { name: "图谱助手" }));
    const file = new File(["png"], "screen.png", { type: "image/png" });
    await user.upload(screen.getByTestId("file-input"), file);
    const textarea = screen.getByPlaceholderText(/敲回车直接发送/);
    await user.type(textarea, "请识别截图里的政策工具");
    await user.keyboard("{Enter}");

    await waitFor(() => {
      expect(apiMocks.uploadAttachment).toHaveBeenCalledWith("sc_1", file);
    });
    expect(apiMocks.sendAgentTurn).toHaveBeenCalledWith(
      expect.objectContaining({
        sessionId: "sess_1",
        attachmentIds: ["att_1"],
        text: expect.stringContaining("请识别截图里的政策工具"),
      }),
    );
  });
});
