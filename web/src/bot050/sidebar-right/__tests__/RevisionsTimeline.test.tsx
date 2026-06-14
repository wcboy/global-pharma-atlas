/**
 * RevisionsTimeline — right-sidebar commit-style timeline tests (Phase 1).
 *
 * Mocks the global fetch (the timeline talks via ApiClient which uses
 * fetch under the hood). Verifies render states, scene binding, op
 * badge mapping, and click-to-expand diff behaviour against the new
 * `/api/commits` endpoint, which returns CommitRead batches.
 */

import { useEffect } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import { RevisionsTimeline } from "../RevisionsTimeline";

const mockFetch = vi.fn();
globalThis.fetch = mockFetch as unknown as typeof fetch;

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function revision(overrides: Partial<Record<string, unknown>> = {}) {
  return {
    id: "rev_1",
    table_name: "entities",
    row_id: "ent_1",
    op: "update",
    before_json: { label: "旧" },
    after_json: { label: "新" },
    actor: "user",
    scene_id: "sc_1",
    commit_id: null as string | null,
    recorded_at: new Date(Date.now() - 30_000).toISOString(),
    ...overrides,
  };
}

/** Wrap one revision in a synthetic_orphan CommitRead the way the
 * backend emits manual edits. */
function orphanCommit(
  rev: ReturnType<typeof revision>,
  overrides: Partial<Record<string, unknown>> = {},
) {
  return {
    id: `orphan:${rev.id}`,
    scene_id: rev.scene_id,
    actor: rev.actor,
    message: null as string | null,
    source: "synthetic_orphan",
    recorded_at: rev.recorded_at,
    revisions: [rev],
    revision_count: 1,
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
        <SeedScene sceneId={sceneId} />
        <RevisionsTimeline />
      </StoreProvider>
    </ApiProvider>,
  );
}

beforeEach(() => {
  mockFetch.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("RevisionsTimeline", () => {
  it("shows '未选择场景' when no scene is active", () => {
    renderWith(null);
    expect(screen.getByText(/未选择场景/)).toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("shows empty-state copy when the scene has no commits", async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({ items: [], total: 0 }));
    renderWith("sc_1");
    expect(await screen.findByText(/暂无提交/)).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringMatching(
        /^http:\/\/localhost:8050\/api\/commits\?(?=.*scene_id=sc_1)(?=.*limit=50)/,
      ),
      expect.any(Object),
    );
  });

  it("renders headline for orphan revisions with op badge after expand", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        items: [
          orphanCommit(
            revision({
              op: "insert",
              before_json: null,
              after_json: { label: "新节点" },
            }),
          ),
          orphanCommit(
            revision({ id: "rev_2", op: "soft_delete", after_json: null }),
          ),
        ],
        total: 2,
      }),
    );
    renderWith("sc_1");
    // Headline visible up-front
    expect(await screen.findByText(/节点 · 新节点/)).toBeInTheDocument();
    expect(screen.getAllByText(/你/).length).toBeGreaterThan(0);
    // Op badges live inside the expanded panel — open one to verify.
    await userEvent.click(
      screen.getByRole("button", { name: /节点 · 新节点/ }),
    );
    expect(await screen.findByText("新增")).toBeInTheDocument();
  });

  it("expands a commit to show before/after JSON when clicked", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({ items: [orphanCommit(revision())], total: 1 }),
    );
    renderWith("sc_1");
    const row = await screen.findByRole("button", { name: /节点 · 新/ });
    expect(screen.queryByText(/变更前/)).not.toBeInTheDocument();
    await userEvent.click(row);
    expect(await screen.findByText(/变更前/)).toBeInTheDocument();
    expect(screen.getByText(/变更后/)).toBeInTheDocument();
  });

  it("re-fetches when the refresh button is clicked", async () => {
    mockFetch
      .mockResolvedValueOnce(jsonResponse({ items: [], total: 0 }))
      .mockResolvedValueOnce(
        jsonResponse({ items: [orphanCommit(revision())], total: 1 }),
      );
    renderWith("sc_1");
    expect(await screen.findByText(/暂无提交/)).toBeInTheDocument();
    const refresh = screen.getByRole("button", { name: /刷新提交历史/ });
    await userEvent.click(refresh);
    await waitFor(() => {
      expect(screen.getByText(/节点 · 新/)).toBeInTheDocument();
    });
  });

  it("formats agent actors as '图谱助手' and shows aggregated counts", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        items: [
          {
            id: "commit_1",
            scene_id: "sc_1",
            actor: "agent:sess-X",
            message: null,
            source: "agent_commit",
            recorded_at: new Date(Date.now() - 30_000).toISOString(),
            revisions: [
              revision({ commit_id: "commit_1" }),
              revision({
                id: "rev_2",
                table_name: "relations",
                op: "insert",
                commit_id: "commit_1",
              }),
            ],
            revision_count: 2,
          },
        ],
        total: 1,
      }),
    );
    renderWith("sc_1");
    expect(await screen.findByText(/图谱助手/)).toBeInTheDocument();
    // Aggregated headline rendered for batches.
    expect(screen.getByText(/节点 ×1/)).toBeInTheDocument();
    expect(screen.getByText(/关系 ×1/)).toBeInTheDocument();
    expect(screen.getByText(/2 项/)).toBeInTheDocument();
  });

  it("re-fetches when revisionsTick is bumped", async () => {
    mockFetch
      .mockResolvedValueOnce(jsonResponse({ items: [], total: 0 }))
      .mockResolvedValueOnce(
        jsonResponse({
          items: [
            orphanCommit(revision({ after_json: { label: "新" } })),
          ],
          total: 1,
        }),
      );
    let store: ReturnType<typeof usePolicyGraphStore> | null = null;
    function Capture({ onStore }: { onStore: (store: ReturnType<typeof usePolicyGraphStore>) => void }) {
      const captured = usePolicyGraphStore();
      useEffect(() => {
        onStore(captured);
      }, [captured, onStore]);
      return null;
    }
    const captureStore = (captured: ReturnType<typeof usePolicyGraphStore>) => {
      store = captured;
    };
    const client = new ApiClient({ baseUrl: "http://localhost:8050" });
    render(
      <ApiProvider client={client}>
        <StoreProvider>
          <SeedScene sceneId="sc_1" />
          <Capture onStore={captureStore} />
          <RevisionsTimeline />
        </StoreProvider>
      </ApiProvider>,
    );
    expect(await screen.findByText(/暂无提交/)).toBeInTheDocument();
    expect(store).not.toBeNull();
    store!.getState().bumpRevisions();
    await waitFor(() => {
      expect(screen.getByText(/节点 · 新/)).toBeInTheDocument();
    });
    expect(mockFetch).toHaveBeenCalledTimes(2);
  });

  it("treats naive ISO timestamps as UTC, not local time (UX-1)", async () => {
    // Pretend backend gave us a naive ISO from 30 seconds ago in UTC.
    // With the (previously broken) local-time interpretation in CST
    // (UTC+8), the formatter would shift by 8 hours. We now render the
    // stamp as Beijing-local clock time, so reconstruct the expected
    // "YYYY/MM/DD HH:mm" the formatter should produce after correctly
    // treating the naive string as UTC and rebasing into Asia/Shanghai.
    const target = new Date(Date.now() - 30_000);
    const naive = target.toISOString().replace("Z", "");
    const expected = target.toLocaleString("zh-CN", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        items: [orphanCommit(revision({ recorded_at: naive }))],
        total: 1,
      }),
    );
    renderWith("sc_1");
    expect(
      await screen.findByText((content) => content.includes(expected)),
    ).toBeInTheDocument();
  });

  function manualCommit(
    id: string,
    rev: ReturnType<typeof revision>,
    overrides: Partial<Record<string, unknown>> = {},
  ) {
    return {
      id,
      scene_id: rev.scene_id,
      actor: rev.actor,
      message: null as string | null,
      source: "manual_edit",
      recorded_at: rev.recorded_at,
      revisions: [{ ...rev, commit_id: id }],
      revision_count: 1,
      ...overrides,
    };
  }

  it("Phase 2B: shows 回到此版本 only on real (non-orphan) older commits", async () => {
    // Three commits — newest first. The orphan one is a pre-Phase-2A
    // legacy revision with no real commit row and so is not a valid
    // restore target. The newest commit has nothing after it to revert.
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        items: [
          manualCommit(
            "commit_new",
            revision({ id: "rev_new", after_json: { label: "新" } }),
          ),
          manualCommit(
            "commit_old",
            revision({
              id: "rev_old",
              op: "insert",
              before_json: null,
              after_json: { label: "老" },
              recorded_at: new Date(Date.now() - 60_000).toISOString(),
            }),
            { recorded_at: new Date(Date.now() - 60_000).toISOString() },
          ),
          orphanCommit(
            revision({
              id: "rev_legacy",
              after_json: { label: "遗留" },
              recorded_at: new Date(Date.now() - 120_000).toISOString(),
            }),
            {
              id: "orphan:rev_legacy",
              recorded_at: new Date(Date.now() - 120_000).toISOString(),
            },
          ),
        ],
        total: 3,
      }),
    );
    renderWith("sc_1");
    await screen.findByText(/节点 · 老/);
    // Exactly one button — on the older real commit. The newest has
    // nothing to roll back AFTER it; the orphan can't be targeted.
    const buttons = screen.getAllByRole("button", { name: /回到此版本/ });
    expect(buttons.length).toBe(1);
    await userEvent.click(buttons[0]);
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText(/将撤销此后/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /确认回滚/ })).toBeInTheDocument();
  });

  it("Phase 2B: confirm calls /api/commits/{id}/restore and refreshes timeline", async () => {
    mockFetch
      .mockResolvedValueOnce(
        jsonResponse({
          items: [
            manualCommit("commit_new", revision({ id: "rev_new" })),
            manualCommit(
              "commit_old",
              revision({
                id: "rev_old",
                op: "insert",
                before_json: null,
                after_json: { label: "老" },
                recorded_at: new Date(Date.now() - 60_000).toISOString(),
              }),
              { recorded_at: new Date(Date.now() - 60_000).toISOString() },
            ),
          ],
          total: 2,
        }),
      )
      // Restore endpoint + the loadSceneGraph parallel reads + the
      // bumpRevisions-triggered re-fetch all return empty bodies; we
      // only care that restore was hit with the right URL.
      .mockResolvedValue(
        jsonResponse({ items: [], total: 0, total_bytes: 0 }),
      );
    renderWith("sc_1");
    await screen.findByText(/节点 · 老/);
    await userEvent.click(
      screen.getByRole("button", { name: /回到此版本/ }),
    );
    await userEvent.click(
      await screen.findByRole("button", { name: /确认回滚/ }),
    );
    await waitFor(() => {
      const restoreCall = mockFetch.mock.calls.find(
        ([url]) =>
          typeof url === "string" &&
          url.endsWith("/api/commits/commit_old/restore"),
      );
      expect(restoreCall).toBeTruthy();
    });
  });
});
