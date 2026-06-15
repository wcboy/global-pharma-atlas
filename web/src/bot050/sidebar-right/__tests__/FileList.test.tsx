/**
 * FileList — right-sidebar attachment browser tests (Phase C Slice D).
 *
 * Mocks the global fetch (FileList uses chat/api.ts which calls fetch
 * directly, not the ApiClient class). Verifies render states, scene
 * binding, click-to-download via window.open, and delete confirm flow.
 */

import { useEffect } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { configureApiRuntime } from "../../api/runtime";
import { ApiProvider } from "../../context/ApiContext";
import { DeleteConfirmProvider } from "../../components/DeleteConfirmBridge";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import { FileList } from "../FileList";

const mockFetch = vi.fn();
globalThis.fetch = mockFetch as unknown as typeof fetch;

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function emptyEnvelope() {
  return jsonResponse({ items: [], total: 0, total_bytes: 0 });
}

function attachment(overrides: Partial<Record<string, unknown>> = {}) {
  return {
    id: "att_1",
    scene_id: "sc_1",
    filename: "policy.md",
    mime_type: "text/markdown",
    size_bytes: 2048,
    sha256: "x".repeat(64),
    uploaded_at: "2026-04-28T03:30:00Z",
    ...overrides,
  };
}

function SeedScene({ sceneId }: { sceneId: string | null }) {
  const store = usePolicyGraphStore();
  useEffect(() => {
    store.setState({ activeSceneId: sceneId });
  }, [sceneId, store]);
  return null;
}

function renderWith(sceneId: string | null) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  render(
    <ApiProvider client={client}>
      <StoreProvider>
        <DeleteConfirmProvider>
          <SeedScene sceneId={sceneId} />
          <FileList />
        </DeleteConfirmProvider>
      </StoreProvider>
    </ApiProvider>,
  );
}

beforeEach(() => {
  mockFetch.mockReset();
  vi.stubGlobal("alert", vi.fn());
  // FileList fetches via chat/api.ts → runtime base URL (not the ApiClient
  // instance below), so pin it explicitly; the URL assertions must not depend
  // on the runtime default (which is 127.0.0.1 outside the dev server).
  configureApiRuntime({ baseUrl: "http://localhost:8050" });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("FileList", () => {
  it("shows '未选择场景' when no scene is active", () => {
    renderWith(null);
    expect(screen.getByText(/未选择场景/)).toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("shows empty-state copy and zero count when the scene has no files", async () => {
    mockFetch.mockResolvedValueOnce(emptyEnvelope());
    renderWith("sc_1");
    expect(await screen.findByText(/尚未上传文件/)).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith(
      "http://localhost:8050/api/scenes/sc_1/attachments",
      expect.objectContaining({ headers: expect.any(Object) }),
    );
  });

  it("renders one row per attachment with size + uploaded_at", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        items: [attachment(), attachment({ id: "att_2", filename: "spec.pdf" })],
        total: 2,
        total_bytes: 4096,
      }),
    );
    renderWith("sc_1");
    expect(await screen.findByText("policy.md")).toBeInTheDocument();
    expect(screen.getByText("spec.pdf")).toBeInTheDocument();
    expect(screen.getByText(/2 个文件 · 4\.0 KB/)).toBeInTheDocument();
  });

  it("fetches the attachment blob and triggers a download when a row is clicked", async () => {
    mockFetch
      .mockResolvedValueOnce(
        jsonResponse({ items: [attachment()], total: 1, total_bytes: 2048 }),
      )
      .mockResolvedValueOnce(
        // String body (not a jsdom Blob): Response.blob() round-trips cleanly
        // across Node versions; wrapping a jsdom Blob trips undici's .stream()
        // on Node 20 (CI) while passing on newer local Node.
        new Response("# policy", { status: 200, headers: { "content-type": "text/markdown" } }),
      );
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    renderWith("sc_1");
    const row = await screen.findByRole("button", { name: /下载 policy\.md/ });
    await userEvent.click(row);
    expect(mockFetch).toHaveBeenNthCalledWith(
      2,
      "http://localhost:8050/api/scenes/sc_1/attachments/att_1",
      expect.objectContaining({ headers: expect.any(Object) }),
    );
    expect(clickSpy).toHaveBeenCalled();
    clickSpy.mockRestore();
  });

  it("deletes after confirm and refetches the list", async () => {
    mockFetch
      .mockResolvedValueOnce(
        jsonResponse({ items: [attachment()], total: 1, total_bytes: 2048 }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(emptyEnvelope());
    renderWith("sc_1");
    const row = await screen.findByText("policy.md");
    expect(row).toBeInTheDocument();

    const del = await screen.findByRole("button", { name: /删除 policy\.md/ });
    await userEvent.click(del);
    await userEvent.click(await screen.findByRole("button", { name: /确认删除/i }));

    await waitFor(() => {
      expect(mockFetch).toHaveBeenNthCalledWith(
        2,
        "http://localhost:8050/api/scenes/sc_1/attachments/att_1",
        expect.objectContaining({ method: "DELETE" }),
      );
    });
    await waitFor(() => {
      expect(screen.queryByText("policy.md")).not.toBeInTheDocument();
    });
  });

  it("aborts delete when the user cancels the confirm dialog", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({ items: [attachment()], total: 1, total_bytes: 2048 }),
    );
    renderWith("sc_1");
    const del = await screen.findByRole("button", { name: /删除 policy\.md/ });
    await userEvent.click(del);
    await userEvent.click(await screen.findByRole("button", { name: /^取消$/ }));

    // Only the initial list call should have happened.
    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(screen.getByText("policy.md")).toBeInTheDocument();
  });

  it("surfaces the error when the list request fails", async () => {
    mockFetch.mockResolvedValueOnce(new Response(null, { status: 500 }));
    renderWith("sc_1");
    expect(await screen.findByText(/listAttachments failed/)).toBeInTheDocument();
  });

  it("re-fetches when the refresh button is clicked", async () => {
    mockFetch
      .mockResolvedValueOnce(emptyEnvelope())
      .mockResolvedValueOnce(
        jsonResponse({
          items: [attachment()],
          total: 1,
          total_bytes: 2048,
        }),
      );
    renderWith("sc_1");
    expect(await screen.findByText(/尚未上传文件/)).toBeInTheDocument();

    const refresh = screen.getByRole("button", { name: /刷新文件列表/ });
    await userEvent.click(refresh);
    expect(await screen.findByText("policy.md")).toBeInTheDocument();
  });
});
