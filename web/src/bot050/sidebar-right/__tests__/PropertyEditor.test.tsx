import { useEffect } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Entity, Group, Relation, Selection } from "../../store";
import { PropertyEditor } from "../PropertyEditor";

function entity(): Entity {
  return {
    id: "ent_a",
    label: "Old entity",
    node_kind: "actor",
    actor_type: "government",
    description_short: "old desc",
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
    label: "old relation",
    interaction_type: "money_flow",
    direction: "directed",
    description_short: "old desc",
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
    label: "Old group",
    description: "old desc",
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

function SeedEditor({
  selection,
  updateEntity = vi.fn(async () => entity()),
  updateRelation = vi.fn(async () => relation()),
  updateGroup = vi.fn(async () => group()),
}: {
  selection: Selection;
  updateEntity?: (id: string, patch: unknown) => Promise<unknown>;
  updateRelation?: (id: string, patch: unknown) => Promise<unknown>;
  updateGroup?: (id: string, patch: unknown) => Promise<unknown>;
}) {
  const store = usePolicyGraphStore();

  useEffect(() => {
    store.setState({
      entities: new Map([["ent_a", entity()]]),
      relations: new Map([["rel_a", relation()]]),
      groups: new Map([["grp_a", group()]]),
      selection,
      updateEntity: updateEntity as never,
      updateRelation: updateRelation as never,
      updateGroup: updateGroup as never,
    });
  }, [selection, store, updateEntity, updateGroup, updateRelation]);

  return null;
}

function renderEditor(props: Parameters<typeof SeedEditor>[0]) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  render(
    <ApiProvider client={client}>
      <StoreProvider>
        <SeedEditor {...props} />
        <PropertyEditor />
      </StoreProvider>
    </ApiProvider>,
  );
}

describe("PropertyEditor", () => {
  it("updates an entity label on blur", async () => {
    const user = userEvent.setup();
    const updateEntity = vi.fn(async () => entity());
    renderEditor({ selection: { type: "entity", id: "ent_a" }, updateEntity });

    const label = await screen.findByLabelText(/label/i);
    await user.clear(label);
    await user.type(label, "New entity");
    await user.tab();

    expect(updateEntity).toHaveBeenCalledWith("ent_a", { label: "New entity" });
  });

  it("updates a relation label on blur", async () => {
    const user = userEvent.setup();
    const updateRelation = vi.fn(async () => relation());
    renderEditor({ selection: { type: "relation", id: "rel_a" }, updateRelation });

    const label = await screen.findByLabelText(/label/i);
    await user.clear(label);
    await user.type(label, "new relation");
    await user.tab();

    expect(updateRelation).toHaveBeenCalledWith("rel_a", { label: "new relation" });
  });

  it("updates a group label on blur", async () => {
    const user = userEvent.setup();
    const updateGroup = vi.fn(async () => group());
    renderEditor({ selection: { type: "group", id: "grp_a" }, updateGroup });

    const label = await screen.findByLabelText(/label/i);
    await user.clear(label);
    await user.type(label, "New group");
    await user.tab();

    expect(updateGroup).toHaveBeenCalledWith("grp_a", { label: "New group" });
  });
});

// Slice K.3 — selecting an entity should surface its sub-entity nesting.
// A parent shows the child list (clickable + unlinkable); a child shows
// a "属于" hint that points back at its parent.

function NestSeed({ selection }: { selection: Selection }) {
  const store = usePolicyGraphStore();
  useEffect(() => {
    const parent = {
      ...entity(),
      id: "ent_parent",
      label: "三甲医院",
      sub_entity_ids: ["ent_child_a", "ent_child_b"],
    } as Entity;
    const childA = { ...entity(), id: "ent_child_a", label: "宣武医院" } as Entity;
    const childB = { ...entity(), id: "ent_child_b", label: "北医三院" } as Entity;
    store.setState({
      entities: new Map([
        ["ent_parent", parent],
        ["ent_child_a", childA],
        ["ent_child_b", childB],
      ]),
      selection,
    });
  }, [selection, store]);
  return null;
}

function renderNestEditor(props: { selection: Selection; updateEntity?: ReturnType<typeof vi.fn> }) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  render(
    <ApiProvider client={client}>
      <StoreProvider>
        <NestSeed selection={props.selection} />
        <PropertyEditor />
      </StoreProvider>
    </ApiProvider>,
  );
  if (props.updateEntity) {
    // user actions go through the action installed on the store at
    // mount time; the test seeds it directly.
    return;
  }
}

describe("PropertyEditor — sub-entity nesting", () => {
  it("lists child entities when a parent is selected", async () => {
    renderNestEditor({ selection: { type: "entity", id: "ent_parent" } });
    expect(await screen.findByText(/子实体 \(2\)/)).toBeInTheDocument();
    expect(screen.getByText("宣武医院")).toBeInTheDocument();
    expect(screen.getByText("北医三院")).toBeInTheDocument();
  });

  it("clicking a child chip selects it", async () => {
    const user = userEvent.setup();
    let probedStore: ReturnType<typeof usePolicyGraphStore> | null = null;
    function Probe({ onStore }: { onStore: (store: ReturnType<typeof usePolicyGraphStore>) => void }) {
      const store = usePolicyGraphStore();
      useEffect(() => {
        onStore(store);
      }, [onStore, store]);
      return null;
    }
    const captureStore = (store: ReturnType<typeof usePolicyGraphStore>) => {
      probedStore = store;
    };
    const client = new ApiClient({ baseUrl: "http://localhost:8050" });
    render(
      <ApiProvider client={client}>
        <StoreProvider>
          <Probe onStore={captureStore} />
          <NestSeed selection={{ type: "entity", id: "ent_parent" }} />
          <PropertyEditor />
        </StoreProvider>
      </ApiProvider>,
    );
    await screen.findByText("宣武医院");
    await user.click(screen.getByRole("button", { name: /选择 宣武医院/ }));
    expect(probedStore).not.toBeNull();
    expect(probedStore!.getState().selection).toEqual({
      type: "entity",
      id: "ent_child_a",
    });
  });

  it("X on a child chip removes it from the parent's sub_entity_ids", async () => {
    const user = userEvent.setup();
    const updateEntity = vi.fn(async () => entity());

    function PatchAction() {
      const store = usePolicyGraphStore();
      useEffect(() => {
        store.setState({ updateEntity: updateEntity as never });
      }, [store]);
      return null;
    }
    const client = new ApiClient({ baseUrl: "http://localhost:8050" });
    render(
      <ApiProvider client={client}>
        <StoreProvider>
          <NestSeed selection={{ type: "entity", id: "ent_parent" }} />
          <PatchAction />
          <PropertyEditor />
        </StoreProvider>
      </ApiProvider>,
    );

    await user.click(
      await screen.findByRole("button", { name: /解除关联 宣武医院/ }),
    );

    expect(updateEntity).toHaveBeenCalledWith("ent_parent", {
      sub_entity_ids: ["ent_child_b"],
    });
  });

  it("a selected child shows a 属于 hint with the parent label", async () => {
    renderNestEditor({ selection: { type: "entity", id: "ent_child_a" } });
    expect(await screen.findByText(/属于父实体/)).toBeInTheDocument();
    expect(screen.getByText("三甲医院")).toBeInTheDocument();
  });
});
