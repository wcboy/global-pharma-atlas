import { useEffect } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import { ApiProvider } from "../../context/ApiContext";
import { DeleteConfirmProvider } from "../../components/DeleteConfirmBridge";
import { StoreProvider } from "../../context/StoreContext";
import { usePolicyGraphStore } from "../../context/policyGraphStoreContext";
import { SceneList } from "../SceneList";

function SeedScenes({
  createSceneAndActivate = vi.fn(async () => undefined),
  loadSceneGraph,
}: {
  createSceneAndActivate?: (input: { name: string; description: string }) => Promise<void>;
  loadSceneGraph: (sceneId: string) => Promise<void>;
}) {
  const store = usePolicyGraphStore();

  useEffect(() => {
    store.setState({
      activeSceneId: "sc_1",
      scenes: [
        { id: "sc_1", name: "Baseline map", entity_count: 2, relation_count: 1 },
        { id: "sc_2", name: "Reform proposal", entity_count: 3, relation_count: 4 },
      ] as never,
      createSceneAndActivate: createSceneAndActivate as never,
      loadSceneGraph,
    });
  }, [createSceneAndActivate, loadSceneGraph, store]);

  return null;
}

function renderSceneList({
  createSceneAndActivate = vi.fn(async () => undefined),
  loadSceneGraph = vi.fn(async () => undefined),
} = {}) {
  const client = new ApiClient({ baseUrl: "http://localhost:8050" });
  render(
    <ApiProvider client={client}>
      <StoreProvider>
        <DeleteConfirmProvider>
          <SeedScenes
            createSceneAndActivate={createSceneAndActivate}
            loadSceneGraph={loadSceneGraph}
          />
          <SceneList />
        </DeleteConfirmProvider>
      </StoreProvider>
    </ApiProvider>,
  );
  return { createSceneAndActivate, loadSceneGraph };
}

describe("SceneList", () => {
  it("renders scenes and marks the active scene", async () => {
    renderSceneList();

    const activeScene = await screen.findByRole("button", { name: /^Baseline map/i });
    expect(activeScene).toHaveAttribute("aria-current", "true");
    expect(screen.getByText("2 entities / 1 relation")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Reform proposal/i })).toBeInTheDocument();
  });

  it("loads a scene graph when a scene is clicked", async () => {
    const user = userEvent.setup();
    const loadSceneGraph = vi.fn(async () => undefined);
    renderSceneList({ loadSceneGraph });

    await user.click(await screen.findByRole("button", { name: /^Reform proposal/i }));

    expect(loadSceneGraph).toHaveBeenCalledWith("sc_2");
  });

  it("creates a scene from the form", async () => {
    const user = userEvent.setup();
    const createSceneAndActivate = vi.fn(async () => undefined);
    renderSceneList({ createSceneAndActivate });

    await user.type(await screen.findByLabelText(/new scene name/i), "New policy map");
    await user.click(screen.getByRole("button", { name: /create scene/i }));

    expect(createSceneAndActivate).toHaveBeenCalledWith({
      name: "New policy map",
      description: "",
    });
  });
});
