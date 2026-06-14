import { useEffect } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { DeleteConfirmProvider } from "../../components/DeleteConfirmBridge";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Issue } from "../../store";
import { IssuesPanel } from "../IssuesPanel";

const FRAME_STORAGE_KEY = "bot050:issues-panel:frame";

function issue(overrides: Partial<Issue> = {}): Issue {
  return {
    id: "iss_a",
    scene_id: "sc_1",
    label: "医疗机构执行动力不足",
    severity: "high",
    status: "open",
    description: "政策执行中存在服务项目、耗材采购与收费衔接问题。",
    anchored_entity_ids: [],
    anchored_relation_ids: [],
    source_doc_ids: [],
    source_refs: [],
    resolution_notes: null,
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

function Seed({ rows }: { rows: Issue[] }) {
  const store = usePolicyGraphStore();
  useEffect(() => {
    store.setState({
      activeSceneId: "sc_1",
      issues: new Map(rows.map((row) => [row.id, row])),
      documents: [],
    });
  }, [rows, store]);
  return null;
}

function renderPanel(rows: Issue[] = [issue()]) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  return render(
    <ApiProvider client={client}>
      <StoreProvider>
        <DeleteConfirmProvider>
          <div className="bot050-layout relative" data-testid="layout-shell">
            <Seed rows={rows} />
            <IssuesPanel />
          </div>
        </DeleteConfirmProvider>
      </StoreProvider>
    </ApiProvider>,
  );
}

function mockLayoutBounds(width: number, height: number) {
  return vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    if (this.classList.contains("bot050-layout")) {
      return {
        x: 0,
        y: 0,
        width,
        height,
        top: 0,
        left: 0,
        right: width,
        bottom: height,
        toJSON: () => ({}),
      };
    }
    return {
      x: 0,
      y: 0,
      width: 0,
      height: 0,
      top: 0,
      left: 0,
      right: 0,
      bottom: 0,
      toJSON: () => ({}),
    };
  });
}

beforeEach(() => {
  mockLayoutBounds(1200, 800);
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

afterEach(() => {
  vi.restoreAllMocks();
});

describe("IssuesPanel", () => {
  it("opens to the left half of the policy graph layout by default", async () => {
    renderPanel();

    fireEvent.click(screen.getByRole("button", { name: /问题面板/ }));

    const panel = await screen.findByTestId("issues-panel");
    expect(panel).toHaveStyle({
      left: "16px",
      top: "16px",
      width: "584px",
      height: "704px",
    });
    expect(screen.getByText("政策落地问题 · 1")).toBeInTheDocument();
  });

  it("restores a manually sized issue panel frame from localStorage", async () => {
    window.localStorage.setItem(
      FRAME_STORAGE_KEY,
      JSON.stringify({ x: 24, y: 32, width: 720, height: 540 }),
    );

    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /问题面板/ }));

    const panel = await screen.findByTestId("issues-panel");
    expect(panel).toHaveStyle({
      left: "24px",
      top: "32px",
      width: "720px",
      height: "540px",
    });
  });

  it("resizes the issue panel and persists the adjusted frame", async () => {
    window.localStorage.setItem(
      FRAME_STORAGE_KEY,
      JSON.stringify({ x: 16, y: 16, width: 500, height: 560 }),
    );

    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /问题面板/ }));

    const panel = await screen.findByTestId("issues-panel");
    const resizeHandle = screen.getByTestId("issues-panel-resize-handle-se");
    fireEvent.pointerDown(resizeHandle, {
      button: 0,
      pointerId: 7,
      clientX: 500,
      clientY: 560,
    });
    fireEvent.pointerMove(window, { pointerId: 7, clientX: 620, clientY: 630 });
    fireEvent.pointerUp(window, { pointerId: 7 });

    expect(panel).toHaveStyle({
      width: "620px",
      height: "630px",
    });
    await waitFor(() => {
      expect(JSON.parse(window.localStorage.getItem(FRAME_STORAGE_KEY) ?? "{}")).toMatchObject({
        width: 620,
        height: 630,
      });
    });
  });

  it("moves the issue panel from the header drag handle and persists position", async () => {
    window.localStorage.setItem(
      FRAME_STORAGE_KEY,
      JSON.stringify({ x: 24, y: 32, width: 600, height: 520 }),
    );

    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /问题面板/ }));

    const panel = await screen.findByTestId("issues-panel");
    const dragHandle = screen.getByTestId("issues-panel-drag-handle");
    fireEvent.pointerDown(dragHandle, {
      button: 0,
      pointerId: 8,
      clientX: 120,
      clientY: 90,
    });
    fireEvent.pointerMove(window, { pointerId: 8, clientX: 170, clientY: 130 });
    fireEvent.pointerUp(window, { pointerId: 8 });

    expect(panel).toHaveStyle({
      left: "74px",
      top: "72px",
      width: "600px",
      height: "520px",
    });
    await waitFor(() => {
      expect(JSON.parse(window.localStorage.getItem(FRAME_STORAGE_KEY) ?? "{}")).toMatchObject({
        x: 74,
        y: 72,
      });
    });
  });

  it.each([
    ["nw", { left: "130px", top: "140px", width: "570px", height: "460px" }],
    ["ne", { left: "100px", top: "140px", width: "630px", height: "460px" }],
    ["sw", { left: "130px", top: "100px", width: "570px", height: "540px" }],
    ["se", { left: "100px", top: "100px", width: "630px", height: "540px" }],
  ] as const)("resizes from the %s corner", async (corner, expectedStyle) => {
    window.localStorage.setItem(
      FRAME_STORAGE_KEY,
      JSON.stringify({ x: 100, y: 100, width: 600, height: 500 }),
    );

    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /问题面板/ }));

    const panel = await screen.findByTestId("issues-panel");
    const resizeHandle = screen.getByTestId(`issues-panel-resize-handle-${corner}`);
    fireEvent.pointerDown(resizeHandle, {
      button: 0,
      pointerId: 9,
      clientX: 300,
      clientY: 300,
    });
    fireEvent.pointerMove(window, { pointerId: 9, clientX: 330, clientY: 340 });
    fireEvent.pointerUp(window, { pointerId: 9 });

    expect(panel).toHaveStyle(expectedStyle);
  });
});
