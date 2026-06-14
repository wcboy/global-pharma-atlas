import { useEffect } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { DeleteConfirmProvider } from "../../components/DeleteConfirmBridge";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import type { Selection } from "../../store";
import { CanvasToolbar } from "../CanvasToolbar";

interface SeedToolbarStateProps {
  createEntity?: (input: unknown) => Promise<unknown>;
  createGroup?: (input: unknown) => Promise<unknown>;
  deleteEntity?: (id: string) => Promise<void>;
  deleteRelation?: (id: string) => Promise<void>;
  deleteGroup?: (id: string) => Promise<void>;
  selection?: Selection;
  selectedEntityIdsForGroup?: Set<string>;
}

function SeedToolbarState({
  createEntity = vi.fn(async () => ({ id: "ent_new" }) as never),
  createGroup = vi.fn(async () => ({ id: "grp_new" }) as never),
  deleteEntity = vi.fn(async () => undefined),
  deleteRelation = vi.fn(async () => undefined),
  deleteGroup = vi.fn(async () => undefined),
  selection = { type: null, id: null },
  selectedEntityIdsForGroup = new Set(),
}: SeedToolbarStateProps) {
  const store = usePolicyGraphStore();

  useEffect(() => {
    store.setState({
      activeSceneId: "sc_1",
      selection,
      selectedEntityIdsForGroup,
      createEntity: createEntity as never,
      createGroup: createGroup as never,
      deleteEntity,
      deleteRelation,
      deleteGroup,
    });
  }, [
    createEntity,
    createGroup,
    deleteEntity,
    deleteGroup,
    deleteRelation,
    selectedEntityIdsForGroup,
    selection,
    store,
  ]);

  return null;
}

function renderToolbar(seedProps: SeedToolbarStateProps = {}) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  render(
    <ApiProvider client={client}>
      <StoreProvider>
        <DeleteConfirmProvider>
          <SeedToolbarState {...seedProps} />
          <CanvasToolbar />
        </DeleteConfirmProvider>
      </StoreProvider>
    </ApiProvider>,
  );
}

describe("CanvasToolbar", () => {
  it("creates a default entity in the active scene", async () => {
    const user = userEvent.setup();
    const createEntity = vi.fn(async () => ({ id: "ent_new" }) as never);
    renderToolbar({ createEntity });

    await user.click(await screen.findByRole("button", { name: /add entity/i }));

    expect(createEntity).toHaveBeenCalledWith({
      label: "New actor",
      node_kind: "actor",
      actor_type: "other",
      created_via: "manual",
    });
  });

  it("deletes the selected entity", async () => {
    const user = userEvent.setup();
    const deleteEntity = vi.fn(async () => undefined);
    renderToolbar({ deleteEntity, selection: { type: "entity", id: "ent_a" } });

    await user.click(await screen.findByRole("button", { name: /delete selected/i }));
    await user.click(await screen.findByRole("button", { name: /确认删除/i }));

    expect(deleteEntity).toHaveBeenCalledWith("ent_a");
  });

  it("deletes the selected relation", async () => {
    const user = userEvent.setup();
    const deleteRelation = vi.fn(async () => undefined);
    renderToolbar({ deleteRelation, selection: { type: "relation", id: "rel_a" } });

    await user.click(await screen.findByRole("button", { name: /delete selected/i }));
    await user.click(await screen.findByRole("button", { name: /确认删除/i }));

    expect(deleteRelation).toHaveBeenCalledWith("rel_a");
  });

  it("deletes the selected group", async () => {
    const user = userEvent.setup();
    const deleteGroup = vi.fn(async () => undefined);
    renderToolbar({ deleteGroup, selection: { type: "group", id: "grp_a" } });

    await user.click(await screen.findByRole("button", { name: /delete selected/i }));
    await user.click(await screen.findByRole("button", { name: /确认删除/i }));

    expect(deleteGroup).toHaveBeenCalledWith("grp_a");
  });

  it("creates a group from selected entity ids", async () => {
    const user = userEvent.setup();
    const createGroup = vi.fn(async () => ({ id: "grp_new" }) as never);
    renderToolbar({
      createGroup,
      selectedEntityIdsForGroup: new Set(["ent_a", "ent_b"]),
    });

    await user.click(await screen.findByRole("button", { name: /add group/i }));

    expect(createGroup).toHaveBeenCalledWith({
      label: "New group",
      semantic_type: "process",
      scene_ids: ["sc_1"],
      member_node_ids: ["ent_a", "ent_b"],
      created_via: "manual",
    });
  });
});
