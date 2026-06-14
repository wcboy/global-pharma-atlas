import { useEffect } from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Entity, Group, Issue, Relation, Selection } from "../../store";
import { SelectionInfo } from "../SelectionInfo";

function entity(): Entity {
  return {
    id: "ent_a",
    label: "Ministry of Health",
    node_kind: "actor",
    actor_type: "government",
    aliases: [],
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Entity;
}

function relation(): Relation {
  return {
    id: "rel_a",
    src_id: "ent_a",
    dst_id: "ent_b",
    scene_ids: ["sc_1"],
    label: "funds",
    interaction_type: "money_flow",
    direction: "directed",
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Relation;
}

function group(): Group {
  return {
    id: "grp_a",
    label: "Care pathway",
    member_node_ids: ["ent_a"],
    scene_ids: ["sc_1"],
    semantic_type: "process",
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Group;
}

function issue(): Issue {
  return {
    id: "iss_a",
    scene_id: "sc_1",
    label: "落地问题",
    severity: "medium",
    status: "open",
    description: "问题说明",
    anchored_entity_ids: ["ent_a"],
    anchored_relation_ids: ["rel_a"],
    source_doc_ids: [],
    resolution_notes: null,
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    citations: [],
    solutions: [
      {
        id: "sol_a",
        issue_id: "iss_a",
        label: "建立商保结算试点",
        description: "先在双通道药店和三甲医院打通。",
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
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as Issue;
}

function SeedSelection({ selection }: { selection: Selection }) {
  const store = usePolicyGraphStore();

  useEffect(() => {
    store.setState({
      entities: new Map([["ent_a", entity()]]),
      relations: new Map([["rel_a", relation()]]),
      groups: new Map([["grp_a", group()]]),
      issues: new Map([["iss_a", issue()]]),
      selection,
    });
  }, [selection, store]);

  return null;
}

function renderSelectionInfo(selection: Selection) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  render(
    <ApiProvider client={client}>
      <StoreProvider>
        <SeedSelection selection={selection} />
        <SelectionInfo />
      </StoreProvider>
    </ApiProvider>,
  );
}

describe("SelectionInfo", () => {
  it("shows helper copy when nothing is selected", () => {
    renderSelectionInfo({ type: null, id: null });

    expect(screen.getByText(/select a graph item/i)).toBeInTheDocument();
  });

  it("shows selected entity details", async () => {
    renderSelectionInfo({ type: "entity", id: "ent_a" });

    expect(await screen.findByText("Ministry of Health")).toBeInTheDocument();
    expect(screen.getByText("entity: government")).toBeInTheDocument();
  });

  it("shows selected relation details", async () => {
    renderSelectionInfo({ type: "relation", id: "rel_a" });

    expect(await screen.findByText("funds")).toBeInTheDocument();
    expect(screen.getByText("relation: money_flow")).toBeInTheDocument();
  });

  it("shows selected group details", async () => {
    renderSelectionInfo({ type: "group", id: "grp_a" });

    expect(await screen.findByText("Care pathway")).toBeInTheDocument();
    expect(screen.getByText("group: process")).toBeInTheDocument();
  });

  it("shows proposed solutions when an issue is selected", async () => {
    renderSelectionInfo({ type: "issue", id: "iss_a" });

    expect(await screen.findByText("落地问题")).toBeInTheDocument();
    expect(screen.getByText("拟解决方案 · 1")).toBeInTheDocument();
    expect(screen.getByText("建立商保结算试点")).toBeInTheDocument();
    expect(screen.getByText("先在双通道药店和三甲医院打通。")).toBeInTheDocument();
  });
});
