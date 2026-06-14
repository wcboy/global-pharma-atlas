import { useEffect } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Issue } from "../../store";
import { IssuePreview } from "../IssuePreview";

const FRAME_STORAGE_KEY = "bot050:issue-preview:frame";

function issue(overrides: Partial<Issue> = {}): Issue {
  return {
    id: "iss_a",
    scene_id: "sc_1",
    label: "保司缺乏专业能力",
    severity: "high",
    status: "open",
    description: "保司在地市级层面无专业团队接住药企风险共担方案。",
    anchored_entity_ids: [],
    anchored_relation_ids: [],
    source_doc_ids: [],
    source_refs: [],
    resolution_notes: "可参考分步推广 + 区县级培训。",
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    solutions: [],
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
    ...overrides,
  } as Issue;
}

function Seed({ issueRow, previewId }: { issueRow: Issue; previewId: string | null }) {
  const store = usePolicyGraphStore();
  useEffect(() => {
    store.setState({
      issues: new Map([[issueRow.id, issueRow]]),
      previewIssueId: previewId,
    });
  }, [issueRow, previewId, store]);
  return null;
}

function renderPreview(opts: { issueRow: Issue; previewId: string | null }) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  return render(
    <ApiProvider client={client}>
      <StoreProvider>
        <Seed {...opts} />
        <IssuePreview />
      </StoreProvider>
    </ApiProvider>,
  );
}

beforeEach(() => {
  const map = new Map<string, string>();
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: {
      getItem: (key: string) => (map.has(key) ? map.get(key)! : null),
      setItem: (key: string, value: string) => map.set(key, value),
      removeItem: (key: string) => map.delete(key),
      clear: () => map.clear(),
      key: (index: number) => Array.from(map.keys())[index] ?? null,
      get length() {
        return map.size;
      },
    },
  });
});

describe("IssuePreview", () => {
  it("renders nothing when previewIssueId is null", () => {
    const { container } = renderPreview({ issueRow: issue(), previewId: null });
    expect(container.querySelector("[data-testid='issue-preview']")).toBeNull();
  });

  it("renders nothing when previewIssueId points at a missing issue", () => {
    const { container } = renderPreview({ issueRow: issue(), previewId: "ghost" });
    expect(container.querySelector("[data-testid='issue-preview']")).toBeNull();
  });

  it("shows label, description, and resolution notes when an issue is previewed", async () => {
    renderPreview({ issueRow: issue(), previewId: "iss_a" });

    expect(await screen.findByText("保司缺乏专业能力")).toBeInTheDocument();
    expect(
      screen.getByText("保司在地市级层面无专业团队接住药企风险共担方案。"),
    ).toBeInTheDocument();
    expect(screen.getByText(/分步推广/)).toBeInTheDocument();
  });

  it("shows nested solution labels and descriptions in 解决思路", async () => {
    renderPreview({
      issueRow: issue({
        resolution_notes: null,
        solutions: [
          {
            id: "sol_1",
            issue_id: "iss_a",
            label: "区县级培训包",
            description: "由医保局牵头组织年度培训。",
            status: "proposed",
            source_doc_ids: [],
            source_refs: [],
            created_via: "manual",
            attributes: {},
            tags: [],
            extra: {},
            citations: [],
            schema_version: 1,
            created_at: "2026-04-26T00:00:00Z",
            updated_at: "2026-04-26T00:00:00Z",
          },
        ],
      }),
      previewId: "iss_a",
    });

    expect(await screen.findByText("区县级培训包")).toBeInTheDocument();
    expect(screen.getByText("由医保局牵头组织年度培训。")).toBeInTheDocument();
  });

  it("close button clears previewIssueId", async () => {
    const client = new ApiClient({ baseUrl: "http://localhost:8050" });
    let storeRef: ReturnType<typeof usePolicyGraphStore> | null = null;
    function Capture() {
      const captured = usePolicyGraphStore();
      useEffect(() => {
        storeRef = captured;
      }, [captured]);
      return null;
    }
    render(
      <ApiProvider client={client}>
        <StoreProvider>
          <Capture />
          <Seed issueRow={issue()} previewId="iss_a" />
          <IssuePreview />
        </StoreProvider>
      </ApiProvider>,
    );
    const close = await screen.findByRole("button", { name: /关闭/ });
    fireEvent.click(close);
    expect(storeRef!.getState().previewIssueId).toBeNull();
  });

  it("restores the last preview window frame from localStorage", async () => {
    window.localStorage.setItem(
      FRAME_STORAGE_KEY,
      JSON.stringify({ x: 120, y: 96, width: 410, height: 430 }),
    );

    renderPreview({ issueRow: issue(), previewId: "iss_a" });

    const preview = await screen.findByTestId("issue-preview");
    expect(preview).toHaveStyle({
      left: "120px",
      top: "96px",
      width: "410px",
      height: "430px",
    });
  });

  it("moves the preview window when dragging the header handle", async () => {
    window.localStorage.setItem(
      FRAME_STORAGE_KEY,
      JSON.stringify({ x: 120, y: 96, width: 410, height: 430 }),
    );
    renderPreview({ issueRow: issue(), previewId: "iss_a" });

    const preview = await screen.findByTestId("issue-preview");
    const dragHandle = screen.getByTestId("issue-preview-drag-handle");
    fireEvent.pointerDown(dragHandle, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerMove(window, { pointerId: 1, clientX: 150, clientY: 132 });
    fireEvent.pointerUp(window, { pointerId: 1 });

    expect(preview).toHaveStyle({
      left: "170px",
      top: "128px",
      width: "410px",
      height: "430px",
    });
  });

  it("keeps preview drag gestures from bubbling into the graph canvas", async () => {
    window.localStorage.setItem(
      FRAME_STORAGE_KEY,
      JSON.stringify({ x: 120, y: 96, width: 410, height: 430 }),
    );
    let parentPointerDowns = 0;
    const client = new ApiClient({ baseUrl: "http://localhost:8050" });
    render(
      <ApiProvider client={client}>
        <StoreProvider>
          <Seed issueRow={issue()} previewId="iss_a" />
          <div onPointerDown={() => parentPointerDowns += 1}>
            <IssuePreview />
          </div>
        </StoreProvider>
      </ApiProvider>,
    );

    const dragHandle = await screen.findByTestId("issue-preview-drag-handle");
    fireEvent.pointerDown(dragHandle, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });

    expect(parentPointerDowns).toBe(0);
  });

  it("resizes the preview window and persists the adjusted size", async () => {
    window.localStorage.setItem(
      FRAME_STORAGE_KEY,
      JSON.stringify({ x: 120, y: 96, width: 410, height: 430 }),
    );
    renderPreview({ issueRow: issue(), previewId: "iss_a" });

    const preview = await screen.findByTestId("issue-preview");
    const resizeHandle = screen.getByTestId("issue-preview-resize-handle");
    fireEvent.pointerDown(resizeHandle, {
      button: 0,
      pointerId: 2,
      clientX: 500,
      clientY: 500,
    });
    fireEvent.pointerMove(window, { pointerId: 2, clientX: 560, clientY: 545 });
    fireEvent.pointerUp(window, { pointerId: 2 });

    expect(preview).toHaveStyle({
      width: "470px",
      height: "475px",
    });
    await waitFor(() => {
      expect(JSON.parse(window.localStorage.getItem(FRAME_STORAGE_KEY) ?? "{}")).toMatchObject({
        width: 470,
        height: 475,
      });
    });
  });
});
