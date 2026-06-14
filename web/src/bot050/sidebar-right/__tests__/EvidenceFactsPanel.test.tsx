import { useEffect } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useStore } from "zustand";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Entity, Issue, Relation, Selection } from "../../store";
import { EvidenceFactsPanel } from "../EvidenceFactsPanel";

const mockFetch = vi.fn();
globalThis.fetch = mockFetch as unknown as typeof fetch;

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function fact(overrides: Record<string, unknown> = {}) {
  return {
    id: "fact_1",
    scene_id: "sc_1",
    fact_type: "metric_observation",
    subject_label: "惠民保",
    predicate: "赔付率",
    object_text: "某地惠民保赔付率约为80%。",
    metric_key: "claim_ratio",
    value: 80,
    value_text: "80%",
    unit: "%",
    time_period: "2024年",
    geography: "某地",
    material_type: "interview",
    confidence: "direct",
    description: null,
    source_doc_ids: ["att_1"],
    source_refs: ["访谈A.txt"],
    linked_entity_ids: ["ent_1"],
    linked_relation_ids: [],
    linked_issue_ids: ["issue_1"],
    linked_solution_ids: ["sol_1"],
    created_via: "llm_agent",
    attributes: {},
    tags: [],
    extra: {},
    citations: [{ doc_id: "att_1", snippet: "赔付率约为80%" }],
    schema_version: 1,
    created_at: "2026-05-20T00:00:00Z",
    updated_at: "2026-05-20T00:00:00Z",
    ...overrides,
  };
}

function entity(overrides: Partial<Entity> = {}): Entity {
  return {
    id: "ent_1",
    label: "惠民保",
    node_kind: "actor",
    actor_type: "payer",
    description_short: null,
    aliases: [],
    sub_entity_ids: [],
    source_refs: [],
    created_via: "llm_agent",
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    schema_version: 1,
    created_at: "2026-05-20T00:00:00Z",
    updated_at: "2026-05-20T00:00:00Z",
    ...overrides,
  };
}

function relation(overrides: Partial<Relation> = {}): Relation {
  return {
    id: "rel_1",
    src_id: "ent_1",
    dst_id: "ent_2",
    scene_ids: ["sc_1"],
    label: "影响",
    interaction_type: "other",
    direction: "directed",
    description_short: null,
    source_refs: [],
    created_via: "llm_agent",
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    schema_version: 1,
    created_at: "2026-05-20T00:00:00Z",
    updated_at: "2026-05-20T00:00:00Z",
    ...overrides,
  };
}

function issue(overrides: Partial<Issue> = {}): Issue {
  return {
    id: "issue_1",
    scene_id: "sc_1",
    label: "赔付率偏高",
    severity: "medium",
    status: "open",
    description: null,
    anchored_entity_ids: ["ent_1"],
    anchored_relation_ids: [],
    source_doc_ids: [],
    resolution_notes: null,
    source_refs: [],
    created_via: "llm_agent",
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    solutions: [
      {
        id: "sol_1",
        issue_id: "issue_1",
        label: "建立赔付监测",
        description: null,
        status: "proposed",
        source_doc_ids: [],
        source_refs: [],
        created_via: "llm_agent",
        attributes: {},
        tags: [],
        extra: {},
        citations: [],
        schema_version: 1,
        created_at: "2026-05-20T00:00:00Z",
        updated_at: "2026-05-20T00:00:00Z",
      },
    ],
    schema_version: 1,
    created_at: "2026-05-20T00:00:00Z",
    updated_at: "2026-05-20T00:00:00Z",
    ...overrides,
  };
}

function SeedScene({
  sceneId,
  selection,
  onSelection,
}: {
  sceneId: string | null;
  selection?: Selection;
  onSelection?: (selection: Selection) => void;
}) {
  const store = usePolicyGraphStore();
  const currentSelection = useStore(store, (state) => state.selection);

  useEffect(() => {
    store.setState({
      activeSceneId: sceneId,
      entities: new Map([["ent_1", entity()]]),
      relations: new Map([["rel_1", relation()]]),
      issues: new Map([["issue_1", issue()]]),
      selection: selection ?? { type: null, id: null },
    });
  }, [sceneId, selection, store]);

  useEffect(() => {
    onSelection?.(currentSelection);
  }, [currentSelection, onSelection]);

  return null;
}

function renderPanel(
  sceneId: string | null,
  options: { selection?: Selection; onSelection?: (selection: Selection) => void } = {},
) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  render(
    <ApiProvider client={client}>
      <StoreProvider>
        <SeedScene sceneId={sceneId} selection={options.selection} onSelection={options.onSelection} />
        <EvidenceFactsPanel />
      </StoreProvider>
    </ApiProvider>,
  );
}

afterEach(() => {
  mockFetch.mockReset();
});

describe("EvidenceFactsPanel", () => {
  it("shows a no-scene message without fetching", () => {
    renderPanel(null);
    expect(screen.getByText(/先选择一个 scene/)).toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("loads and renders facts with linked objects and citations", async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({ items: [fact()], total: 1 }));
    renderPanel("sc_1");

    expect(await screen.findByText("惠民保")).toBeInTheDocument();
    expect(screen.getByText(/某地惠民保赔付率约为80%/)).toBeInTheDocument();
    expect(screen.getByText("方案 · 建立赔付监测")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /事实 惠民保 引用原文 1 条/ })).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith(
      "http://localhost:8050/api/scenes/sc_1/facts",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("filters facts by search text", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        items: [fact(), fact({ id: "fact_2", subject_label: "专班机制", object_text: "专班推进目录落地。" })],
        total: 2,
      }),
    );
    renderPanel("sc_1");

    await screen.findByText("惠民保");
    await userEvent.type(screen.getByPlaceholderText(/搜索参保率/), "专班");

    expect(await screen.findByText("专班机制")).toBeInTheDocument();
    expect(screen.queryByText("惠民保")).not.toBeInTheDocument();
  });

  it("clicking linked entity chip selects that entity", async () => {
    const selectionSpy = vi.fn();
    mockFetch.mockResolvedValueOnce(jsonResponse({ items: [fact()], total: 1 }));
    renderPanel("sc_1", { onSelection: selectionSpy });

    await userEvent.click(await screen.findByRole("button", { name: /节点 · 惠民保/ }));

    await waitFor(() => {
      expect(selectionSpy).toHaveBeenLastCalledWith({ type: "entity", id: "ent_1" });
    });
  });
});
