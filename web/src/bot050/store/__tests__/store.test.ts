import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../../api";
import * as chatApi from "../../chat/api";
import { createPolicyGraphStore } from "../policyGraphStore";

function fakeClient(): ApiClient {
  return new ApiClient({ baseUrl: "http://localhost:8050" });
}

describe("policyGraphStore — initial state", () => {
  it("starts with empty collections and no active scene", () => {
    const store = createPolicyGraphStore(fakeClient());
    const s = store.getState();

    expect(s.scenes).toEqual([]);
    expect(s.activeSceneId).toBeNull();
    expect(s.entities.size).toBe(0);
    expect(s.relations.size).toBe(0);
    expect(s.groups.size).toBe(0);
    expect(s.documents).toEqual([]);
    expect(s.selectedNarratives).toEqual([]);
    expect(s.selectedEntityIdsForGroup.size).toBe(0);
    expect(s.selection).toEqual({ type: null, id: null });
  });

  it("exposes all action methods", () => {
    const store = createPolicyGraphStore(fakeClient());
    const s = store.getState();

    expect(typeof s.loadScenes).toBe("function");
    expect(typeof s.setActiveScene).toBe("function");
    expect(typeof s.createEntity).toBe("function");
    expect(typeof s.updateEntity).toBe("function");
    expect(typeof s.deleteEntity).toBe("function");
    expect(typeof s.createRelation).toBe("function");
    expect(typeof s.updateRelation).toBe("function");
    expect(typeof s.deleteRelation).toBe("function");
    expect(typeof s.createGroup).toBe("function");
    expect(typeof s.updateGroup).toBe("function");
    expect(typeof s.deleteGroup).toBe("function");
    expect(typeof s.setSelection).toBe("function");
    expect(typeof s.loadSceneGraph).toBe("function");
    expect(typeof s.loadNarrativesForSelection).toBe("function");
    expect(typeof s.createSceneAndActivate).toBe("function");
    expect(typeof s.toggleEntityForGroupSelection).toBe("function");
  });
});

describe("policyGraphStore — setActiveScene + setSelection", () => {
  it("setActiveScene updates state synchronously", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.getState().setActiveScene("sc_1");
    expect(store.getState().activeSceneId).toBe("sc_1");

    store.getState().setActiveScene(null);
    expect(store.getState().activeSceneId).toBeNull();
  });

  it("setSelection updates state synchronously", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.getState().setSelection({ type: "entity", id: "ent_a" });
    expect(store.getState().selection).toEqual({ type: "entity", id: "ent_a" });

    store.getState().setSelection({ type: null, id: null });
    expect(store.getState().selection).toEqual({ type: null, id: null });
  });
});

describe("policyGraphStore — requestRelayout", () => {
  it("bumps layoutNonce", () => {
    const store = createPolicyGraphStore(fakeClient());
    expect(store.getState().layoutNonce).toBe(0);

    store.getState().requestRelayout();
    expect(store.getState().layoutNonce).toBe(1);

    store.getState().requestRelayout();
    expect(store.getState().layoutNonce).toBe(2);
  });

  it("sets layoutStrategy from the optional argument", () => {
    const store = createPolicyGraphStore(fakeClient());
    expect(store.getState().layoutStrategy).toBe("cluster");
    store.getState().requestRelayout("network_density");
    expect(store.getState().layoutStrategy).toBe("network_density");
    store.getState().requestRelayout("circle");
    expect(store.getState().layoutStrategy).toBe("circle");
    store.getState().requestRelayout("cluster");
    expect(store.getState().layoutStrategy).toBe("cluster");
  });

  it("does not throw when an active scene exists (handles localStorage if available)", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.getState().setActiveScene("sc_1");
    expect(() => store.getState().requestRelayout()).not.toThrow();
    expect(store.getState().layoutNonce).toBe(1);
  });

  it("does not throw when no scene is active, but still bumps the nonce", () => {
    const store = createPolicyGraphStore(fakeClient());
    expect(store.getState().activeSceneId).toBeNull();
    expect(() => store.getState().requestRelayout()).not.toThrow();
    expect(store.getState().layoutNonce).toBe(1);
  });
});

describe("policyGraphStore — group entity selection", () => {
  it("toggles entity ids for group creation", () => {
    const store = createPolicyGraphStore(fakeClient());

    store.getState().toggleEntityForGroupSelection("ent_a");
    expect(Array.from(store.getState().selectedEntityIdsForGroup)).toEqual(["ent_a"]);

    store.getState().toggleEntityForGroupSelection("ent_a");
    expect(store.getState().selectedEntityIdsForGroup.size).toBe(0);
  });
});

describe("policyGraphStore — loadScenes", () => {
  it("calls api.listScenes and stores result", async () => {
    const client = fakeClient();
    const sceneList = [{ id: "sc_1", name: "demo", entity_count: 0, relation_count: 0 }];
    vi.spyOn(client, "listScenes").mockResolvedValueOnce(sceneList as never);
    const store = createPolicyGraphStore(client);

    await store.getState().loadScenes();

    expect(store.getState().scenes).toEqual(sceneList);
  });
});

describe("policyGraphStore — createSceneAndActivate", () => {
  it("creates a scene, appends it with zero counts, and loads its graph", async () => {
    const client = fakeClient();
    const created = makeScene("sc_new", "New scene");
    vi.spyOn(client, "createScene").mockResolvedValueOnce(created as never);
    const loadSceneGraph = vi.fn(async () => undefined);
    const store = createPolicyGraphStore(client);
    store.setState({ loadSceneGraph });

    await store.getState().createSceneAndActivate({ name: "New scene", description: "" } as never);

    expect(client.createScene).toHaveBeenCalledWith({ name: "New scene", description: "" });
    expect(store.getState().scenes).toContainEqual({
      ...created,
      entity_count: 0,
      relation_count: 0,
    });
    expect(loadSceneGraph).toHaveBeenCalledWith("sc_new");
  });
});

describe("policyGraphStore — renameScene", () => {
  it("persists a trimmed name and applies the server-normalized scene payload", async () => {
    const client = fakeClient();
    const original = {
      ...makeScene("sc_1", "Old"),
      entity_count: 2,
      relation_count: 3,
    };
    const updated = {
      ...makeScene("sc_1", "New"),
      updated_at: "2026-04-27T00:00:00Z",
    };
    vi.spyOn(client, "updateScene").mockResolvedValueOnce(updated as never);
    const store = createPolicyGraphStore(client);
    store.setState({ scenes: [original] });

    await store.getState().renameScene("sc_1", "  New  ");

    expect(client.updateScene).toHaveBeenCalledWith("sc_1", { name: "New" });
    expect(store.getState().scenes).toEqual([
      {
        ...updated,
        entity_count: 2,
        relation_count: 3,
      },
    ]);
  });
});

describe("policyGraphStore — deleteScene", () => {
  it("keeps the deleted scene removed when the post-delete refresh fails", async () => {
    const client = fakeClient();
    const target = {
      ...makeScene("sc_delete", "Delete me"),
      entity_count: 1,
      relation_count: 1,
    };
    const sibling = {
      ...makeScene("sc_keep", "Keep me"),
      entity_count: 2,
      relation_count: 2,
    };
    vi.spyOn(client, "deleteScene").mockResolvedValueOnce(undefined as never);
    vi.spyOn(client, "listScenes").mockRejectedValueOnce(new Error("refresh failed"));
    const store = createPolicyGraphStore(client);
    store.setState({
      scenes: [target, sibling],
      activeSceneId: "sc_delete",
      entities: new Map([["ent_a", {} as never]]),
      relations: new Map([["rel_a", {} as never]]),
      groups: new Map([["grp_a", {} as never]]),
      issues: new Map([["issue_a", {} as never]]),
      selection: { type: "entity", id: "ent_a" },
    });

    await store.getState().deleteScene("sc_delete");

    expect(store.getState().scenes).toEqual([sibling]);
    expect(store.getState().activeSceneId).toBeNull();
    expect(store.getState().entities.size).toBe(0);
    expect(store.getState().relations.size).toBe(0);
    expect(store.getState().groups.size).toBe(0);
    expect(store.getState().issues.size).toBe(0);
    expect(store.getState().selection).toEqual({ type: null, id: null });
  });
});

describe("policyGraphStore — loadSceneGraph", () => {
  it("loads entities, relations, and groups for the scene", async () => {
    const client = fakeClient();
    const entity = makeEntity("ent_a", "Ministry of Health");
    const relation = makeRelation("rel_a", ["sc_1"]);
    const group = makeGroup("grp_a", "sc_1", ["ent_a"]);
    const graph = {
      scene: makeScene("sc_1", "Scene"),
      entities: [entity],
      relations: [relation],
      groups: [group],
    };
    vi.spyOn(client, "getSceneGraphLite").mockResolvedValue(graph as never);
    vi.spyOn(client, "getSceneGraph").mockResolvedValue(graph as never);
    // loadSceneGraph also fetches issues + documents in the background. Without
    // these mocks the un-spied calls fall through to real fetch() against
    // the configured baseUrl — which, when a dev server is running, can
    // succeed or hang depending on the route, making this test flaky.
    vi.spyOn(client, "listIssues").mockResolvedValueOnce([] as never);
    vi.spyOn(client, "listDocuments").mockResolvedValueOnce([] as never);
    // Cite-2: loadSceneGraph also pulls chat attachments. Mock so the
    // test doesn't rely on a live dev server.
    vi.spyOn(chatApi, "listAttachments").mockResolvedValueOnce({
      items: [],
      total: 0,
      total_bytes: 0,
    } as never);
    const store = createPolicyGraphStore(client);
    store.setState({ selection: { type: "entity", id: "ent_stale" } });

    await store.getState().loadSceneGraph("sc_1");

    expect(client.getSceneGraphLite).toHaveBeenCalledWith("sc_1");
    expect(store.getState().activeSceneId).toBe("sc_1");
    expect(store.getState().entities.get("ent_a")).toEqual(entity);
    expect(store.getState().relations.get("rel_a")).toEqual(relation);
    expect(store.getState().groups.get("grp_a")).toEqual(group);
    expect(store.getState().selection).toEqual({ type: null, id: null });
    expect(store.getState().selectedEntityIdsForGroup.size).toBe(0);
    expect(store.getState().loadingSceneId).toBeNull();
  });

  it("commits graph rows before auxiliary scene metadata finishes", async () => {
    const client = fakeClient();
    const entity = makeEntity("ent_a", "Ministry of Health");
    const relation = makeRelation("rel_a", ["sc_1"]);
    const group = makeGroup("grp_a", "sc_1", ["ent_a"]);
    let resolveFullGraph: (value: unknown) => void = () => undefined;
    const fullGraph = new Promise((resolve) => {
      resolveFullGraph = resolve;
    });
    vi.spyOn(client, "getSceneGraphLite").mockResolvedValueOnce({
      scene: makeScene("sc_1", "Scene"),
      entities: [entity],
      relations: [relation],
      groups: [group],
    } as never);
    vi.spyOn(client, "getSceneGraph").mockReturnValueOnce(fullGraph as never);

    let resolveIssues: (value: unknown) => void = () => undefined;
    let resolveDocuments: (value: unknown) => void = () => undefined;
    let resolveAttachments: (value: unknown) => void = () => undefined;
    const issues = new Promise((resolve) => {
      resolveIssues = resolve;
    });
    const documents = new Promise((resolve) => {
      resolveDocuments = resolve;
    });
    const attachments = new Promise((resolve) => {
      resolveAttachments = resolve;
    });
    vi.spyOn(client, "listIssues").mockReturnValueOnce(issues as never);
    vi.spyOn(client, "listDocuments").mockReturnValueOnce(documents as never);
    vi.spyOn(chatApi, "listAttachments").mockReturnValueOnce(attachments as never);

    const store = createPolicyGraphStore(client);
    const load = store.getState().loadSceneGraph("sc_1");

    try {
      await Promise.resolve();
      await Promise.resolve();

      expect(store.getState().activeSceneId).toBe("sc_1");
      expect(store.getState().loadingSceneId).toBeNull();
      expect(store.getState().entities.get("ent_a")).toEqual(entity);
      expect(store.getState().relations.get("rel_a")).toEqual(relation);
      expect(store.getState().groups.get("grp_a")).toEqual(group);
      expect(store.getState().issues.size).toBe(0);
      expect(store.getState().documents).toEqual([]);
      expect(store.getState().attachments.size).toBe(0);
    } finally {
      resolveIssues([{ id: "issue_1" }]);
      resolveFullGraph({
        scene: makeScene("sc_1", "Scene"),
        entities: [{ ...entity, citations: [{ doc_id: "doc_1" }] }],
        relations: [relation],
        groups: [group],
      });
      resolveDocuments([{ id: "doc_1" }]);
      resolveAttachments({
        items: [{ id: "att_1" }],
        total: 1,
        total_bytes: 1,
      });
      await load;
    }

    await Promise.resolve();
    await Promise.resolve();
    expect(store.getState().issues.has("issue_1")).toBe(true);
    expect(store.getState().entities.get("ent_a")?.citations).toEqual([{ doc_id: "doc_1" }]);
    expect(store.getState().documents).toEqual([{ id: "doc_1" }]);
    expect(store.getState().attachments.has("att_1")).toBe(true);
  });

  it("ignores stale loadSceneGraph responses when a newer scene was requested", async () => {
    const client = fakeClient();
    const entityA = makeEntity("ent_a", "Scene A");
    const entityB = makeEntity("ent_b", "Scene B");

    let resolveA: (value: unknown) => void = () => undefined;
    let resolveB: (value: unknown) => void = () => undefined;
    const graphA = new Promise((resolve) => {
      resolveA = resolve;
    });
    const graphB = new Promise((resolve) => {
      resolveB = resolve;
    });

    const graphForScene = (sceneId: string) => {
      if (sceneId === "sc_a") return graphA as never;
      if (sceneId === "sc_b") return graphB as never;
      return Promise.resolve({
        scene: makeScene(sceneId, "Scene"),
        entities: [],
        relations: [],
        groups: [],
      }) as never;
    };
    vi.spyOn(client, "getSceneGraphLite").mockImplementation(graphForScene);
    vi.spyOn(client, "getSceneGraph").mockImplementation(graphForScene);
    vi.spyOn(client, "listIssues").mockResolvedValue([] as never);
    vi.spyOn(client, "listDocuments").mockResolvedValue([] as never);
    vi.spyOn(chatApi, "listAttachments").mockResolvedValue({
      items: [],
      total: 0,
      total_bytes: 0,
    } as never);

    const store = createPolicyGraphStore(client);
    const loadA = store.getState().loadSceneGraph("sc_a");
    const loadB = store.getState().loadSceneGraph("sc_b");

    resolveB({
      scene: makeScene("sc_b", "Scene B"),
      entities: [entityB],
      relations: [],
      groups: [],
    });
    await loadB;
    resolveA({
      scene: makeScene("sc_a", "Scene A"),
      entities: [entityA],
      relations: [],
      groups: [],
    });
    await loadA;

    expect(store.getState().activeSceneId).toBe("sc_b");
    expect(store.getState().entities.get("ent_b")).toEqual(entityB);
    expect(store.getState().entities.has("ent_a")).toBe(false);
    expect(store.getState().loadingSceneId).toBeNull();
  });
});

import type { components } from "../../types/api";

type Entity = components["schemas"]["EntityRead"];
type Scene = components["schemas"]["SceneRead"];

function makeScene(id: string, name: string): Scene {
  return {
    id,
    name,
    description: null,
    attributes: {},
    tags: [],
    extra: {},
    schema_version: 1,
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  };
}

function makeEntity(id: string, label: string): Entity {
  return {
    id,
    label,
    actor_type: "government",
    aliases: [],
    attributes: {},
    tags: [],
    schema_version: 1,
    deleted_at: null,
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as unknown as Entity;
}

describe("policyGraphStore — createEntity (optimistic + rollback)", () => {
  it("inserts optimistic placeholder, replaces with server result on success", async () => {
    const client = fakeClient();
    const real = makeEntity("ent_real", "Ministry of Health");
    vi.spyOn(client, "createEntity").mockResolvedValueOnce(real as never);
    const store = createPolicyGraphStore(client);

    const promise = store.getState().createEntity({
      label: "Ministry of Health",
      actor_type: "government",
    } as never);

    // Optimistic placeholder should be visible BEFORE the await resolves.
    const intermediate = Array.from(store.getState().entities.values());
    expect(intermediate).toHaveLength(1);
    expect(intermediate[0].id.startsWith("temp-")).toBe(true);

    const result = await promise;
    expect(result).toEqual(real);
    const finalEntities = Array.from(store.getState().entities.values());
    expect(finalEntities).toHaveLength(1);
    expect(finalEntities[0].id).toBe("ent_real");
    // No leftover temp-id
    expect(store.getState().entities.has(intermediate[0].id)).toBe(false);
  });

  it("rolls back on failure", async () => {
    const client = fakeClient();
    vi.spyOn(client, "createEntity").mockRejectedValueOnce(new Error("boom"));
    const store = createPolicyGraphStore(client);

    await expect(
      store.getState().createEntity({ label: "X", actor_type: "government" } as never),
    ).rejects.toThrow("boom");

    expect(store.getState().entities.size).toBe(0);
  });
});

describe("policyGraphStore — updateEntity (optimistic + rollback)", () => {
  it("applies patch optimistically, persists on success", async () => {
    const client = fakeClient();
    const seeded = makeEntity("ent_a", "Original");
    const updated = { ...seeded, label: "Updated" };
    vi.spyOn(client, "updateEntity").mockResolvedValueOnce(updated as never);
    const store = createPolicyGraphStore(client);
    store.setState({ entities: new Map([["ent_a", seeded]]) });

    const promise = store.getState().updateEntity("ent_a", { label: "Updated" } as never);
    expect(store.getState().entities.get("ent_a")?.label).toBe("Updated");

    const result = await promise;
    expect(result).toEqual(updated);
  });

  it("rolls back to original on failure", async () => {
    const client = fakeClient();
    const seeded = makeEntity("ent_a", "Original");
    vi.spyOn(client, "updateEntity").mockRejectedValueOnce(new Error("nope"));
    const store = createPolicyGraphStore(client);
    store.setState({ entities: new Map([["ent_a", seeded]]) });

    await expect(
      store.getState().updateEntity("ent_a", { label: "Updated" } as never),
    ).rejects.toThrow("nope");

    expect(store.getState().entities.get("ent_a")?.label).toBe("Original");
  });
});

describe("policyGraphStore — deleteEntity (optimistic + rollback)", () => {
  it("removes optimistically, completes on success", async () => {
    const client = fakeClient();
    const seeded = makeEntity("ent_a", "X");
    vi.spyOn(client, "deleteEntity").mockResolvedValueOnce(undefined as never);
    const store = createPolicyGraphStore(client);
    store.setState({ entities: new Map([["ent_a", seeded]]) });

    const promise = store.getState().deleteEntity("ent_a");
    expect(store.getState().entities.size).toBe(0);
    await promise;
    expect(store.getState().entities.size).toBe(0);
  });

  it("restores on failure", async () => {
    const client = fakeClient();
    const seeded = makeEntity("ent_a", "X");
    vi.spyOn(client, "deleteEntity").mockRejectedValueOnce(new Error("nope"));
    const store = createPolicyGraphStore(client);
    store.setState({ entities: new Map([["ent_a", seeded]]) });

    await expect(store.getState().deleteEntity("ent_a")).rejects.toThrow("nope");
    expect(store.getState().entities.get("ent_a")).toEqual(seeded);
  });
});

import {
  selectVisibleEntities,
  selectVisibleRelations,
  selectVisibleGroups,
} from "../selectors";

type Relation = components["schemas"]["RelationRead"];
type Group = components["schemas"]["GroupRead"];
type Narrative = components["schemas"]["NarrativeRead"];

function makeRelation(id: string, sceneIds: string[]): Relation {
  return {
    id,
    src_id: "ent_a",
    dst_id: "ent_b",
    interaction_type: "money_flow",
    direction: "directed",
    scene_ids: sceneIds,
    attributes: {},
    tags: [],
    schema_version: 1,
    deleted_at: null,
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as unknown as Relation;
}

function makeGroup(id: string, sceneId: string, members: string[]): Group {
  return {
    id,
    label: `g-${id}`,
    semantic_type: "process",
    // backend GroupRead exposes scene_ids (plural) and member_node_ids
    scene_ids: [sceneId],
    member_node_ids: members,
    attributes: {},
    tags: [],
    schema_version: 1,
    deleted_at: null,
    created_at: "2026-04-26T00:00:00Z",
    updated_at: "2026-04-26T00:00:00Z",
  } as unknown as Group;
}

function makeNarrative(id: string, parentType: "entity" | "relation", parentId: string): Narrative {
  return {
    id,
    parent_type: parentType,
    parent_id: parentId,
    scene_id: "sc_1",
    text: `narrative-${id}`,
    source_ref: null,
    content_hash: null,
    schema_version: 1,
    attributes: {},
    extra: {},
    extracted_at: "2026-04-26T00:00:00Z",
  };
}

describe("policyGraphStore — loadNarrativesForSelection", () => {
  it("loads narratives for the selected entity in the active scene", async () => {
    const client = fakeClient();
    const narrative = makeNarrative("nar_1", "entity", "ent_a");
    vi.spyOn(client, "listNarratives").mockResolvedValueOnce([narrative] as never);
    const store = createPolicyGraphStore(client);
    store.setState({
      activeSceneId: "sc_1",
      selection: { type: "entity", id: "ent_a" },
    });

    await store.getState().loadNarrativesForSelection();

    expect(client.listNarratives).toHaveBeenCalledWith({
      parentType: "entity",
      parentId: "ent_a",
      sceneId: "sc_1",
    });
    expect(store.getState().selectedNarratives).toEqual([narrative]);
  });

  it("clears narratives without calling the API for group selection", async () => {
    const client = fakeClient();
    const spy = vi.spyOn(client, "listNarratives");
    const store = createPolicyGraphStore(client);
    store.setState({
      selectedNarratives: [makeNarrative("nar_1", "entity", "ent_a")],
      selection: { type: "group", id: "grp_a" },
    });

    await store.getState().loadNarrativesForSelection();

    expect(spy).not.toHaveBeenCalled();
    expect(store.getState().selectedNarratives).toEqual([]);
  });
});

describe("policyGraphStore — delete selection cleanup", () => {
  it("clears selection after deleting the selected entity", async () => {
    const client = fakeClient();
    const seeded = makeEntity("ent_a", "Selected");
    vi.spyOn(client, "deleteEntity").mockResolvedValueOnce(undefined as never);
    const store = createPolicyGraphStore(client);
    store.setState({
      entities: new Map([["ent_a", seeded]]),
      selection: { type: "entity", id: "ent_a" },
    });

    await store.getState().deleteEntity("ent_a");

    expect(store.getState().selection).toEqual({ type: null, id: null });
  });

  it("clears selection after deleting the selected relation", async () => {
    const client = fakeClient();
    const seeded = makeRelation("rel_a", ["sc_1"]);
    vi.spyOn(client, "deleteRelation").mockResolvedValueOnce(undefined as never);
    const store = createPolicyGraphStore(client);
    store.setState({
      relations: new Map([["rel_a", seeded]]),
      selection: { type: "relation", id: "rel_a" },
    });

    await store.getState().deleteRelation("rel_a");

    expect(store.getState().selection).toEqual({ type: null, id: null });
  });

  it("clears selection after deleting the selected group", async () => {
    const client = fakeClient();
    const seeded = makeGroup("grp_a", "sc_1", ["ent_a"]);
    vi.spyOn(client, "deleteGroup").mockResolvedValueOnce(undefined as never);
    const store = createPolicyGraphStore(client);
    store.setState({
      groups: new Map([["grp_a", seeded]]),
      selection: { type: "group", id: "grp_a" },
    });

    await store.getState().deleteGroup("grp_a");

    expect(store.getState().selection).toEqual({ type: null, id: null });
  });

  it("restores the previous selection when a selected entity delete fails", async () => {
    const client = fakeClient();
    const seeded = makeEntity("ent_a", "Selected");
    vi.spyOn(client, "deleteEntity").mockRejectedValueOnce(new Error("nope"));
    const store = createPolicyGraphStore(client);
    store.setState({
      entities: new Map([["ent_a", seeded]]),
      selection: { type: "entity", id: "ent_a" },
    });

    await expect(store.getState().deleteEntity("ent_a")).rejects.toThrow("nope");

    expect(store.getState().entities.get("ent_a")).toEqual(seeded);
    expect(store.getState().selection).toEqual({ type: "entity", id: "ent_a" });
  });
});

describe("selectors", () => {
  it("selectVisibleRelations returns [] when no active scene", () => {
    const store = createPolicyGraphStore(fakeClient());
    expect(selectVisibleRelations(store.getState())).toEqual([]);
  });

  it("selectVisibleRelations filters by activeSceneId", () => {
    const store = createPolicyGraphStore(fakeClient());
    const r1 = makeRelation("r1", ["sc_1"]);
    const r2 = makeRelation("r2", ["sc_2"]);
    const r3 = makeRelation("r3", ["sc_1", "sc_2"]);
    store.setState({
      relations: new Map([
        ["r1", r1],
        ["r2", r2],
        ["r3", r3],
      ]),
      activeSceneId: "sc_1",
    });

    const visible = selectVisibleRelations(store.getState());
    expect(visible.map((r) => r.id).sort()).toEqual(["r1", "r3"]);
  });

  it("selectVisibleEntities returns entities referenced by visible relations", () => {
    const store = createPolicyGraphStore(fakeClient());
    const a = makeEntity("ent_a", "A");
    const b = makeEntity("ent_b", "B");
    const orphan = makeEntity("ent_c", "C"); // not referenced by any visible relation
    const r1 = makeRelation("r1", ["sc_1"]);
    store.setState({
      entities: new Map([
        ["ent_a", a],
        ["ent_b", b],
        ["ent_c", orphan],
      ]),
      relations: new Map([["r1", r1]]),
      activeSceneId: "sc_1",
    });

    const visible = selectVisibleEntities(store.getState());
    expect(visible.map((e) => e.id).sort()).toEqual(["ent_a", "ent_b"]);
  });

  it("selectVisibleGroups filters by scene_id", () => {
    const store = createPolicyGraphStore(fakeClient());
    const g1 = makeGroup("g1", "sc_1", []);
    const g2 = makeGroup("g2", "sc_2", []);
    store.setState({
      groups: new Map([
        ["g1", g1],
        ["g2", g2],
      ]),
      activeSceneId: "sc_1",
    });

    const visible = selectVisibleGroups(store.getState());
    expect(visible.map((g) => g.id)).toEqual(["g1"]);
  });
});

// Slice K (sub-entity collapse) — entities can carry `sub_entity_ids`
// pointing at more-specific child rows. Default canvas behavior is to
// HIDE children and REROUTE their relations to the parent so the parent
// inherits the children's edges. Toggling the parent into
// `expandedParentIds` un-hides the children + emits dashed containment
// edges parent→child.

function makeEntityWithChildren(id: string, label: string, children: string[]): Entity {
  return {
    ...makeEntity(id, label),
    sub_entity_ids: children,
  } as unknown as Entity;
}

function makeRelationBetween(id: string, src: string, dst: string, scene = "sc_1"): Relation {
  return {
    ...makeRelation(id, [scene]),
    src_id: src,
    dst_id: dst,
  } as unknown as Relation;
}

describe("policyGraphStore — expandedParentIds", () => {
  it("starts empty", () => {
    const store = createPolicyGraphStore(fakeClient());
    expect(store.getState().expandedParentIds.size).toBe(0);
  });

  it("toggleParentExpanded flips membership", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.getState().toggleParentExpanded("ent_parent");
    expect(store.getState().expandedParentIds.has("ent_parent")).toBe(true);
    store.getState().toggleParentExpanded("ent_parent");
    expect(store.getState().expandedParentIds.has("ent_parent")).toBe(false);
  });
});

describe("selectors — selectDisplayGraph (sub-entity collapse)", () => {
  it("includes instrument entities and relations touching them in the canvas", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    const regulator = makeEntity("ent_regulator", "国家医保局");
    const insurer = makeEntity("ent_insurer", "商业保险公司");
    const policyTool = {
      ...makeEntity("ent_tool", "口腔种植体系统集中带量采购"),
      node_kind: "instrument",
      actor_type: "other",
    } as unknown as Entity;
    const toolEdge = makeRelationBetween("rel_tool", "ent_regulator", "ent_tool");
    const actorEdge = makeRelationBetween("rel_actor", "ent_regulator", "ent_insurer");
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_regulator", regulator],
        ["ent_insurer", insurer],
        ["ent_tool", policyTool],
      ]),
      relations: new Map([
        ["rel_tool", toolEdge],
        ["rel_actor", actorEdge],
      ]),
    });

    const dg = selectDisplayGraph(store.getState());

    expect(dg.entities.map((e) => e.id).sort()).toEqual([
      "ent_insurer",
      "ent_regulator",
      "ent_tool",
    ]);
    expect(dg.relations.map((r) => r.id).sort()).toEqual(["rel_actor", "rel_tool"]);
  });

  it("does not surface a postprocess category parent when only its child has relations", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    const parent = {
      ...makeEntityWithChildren("ent_parent", "政府监管", ["ent_child"]),
      attributes: { postprocess_scene_ids: ["sc_1"], postprocess_role: "category_parent" },
    } as unknown as Entity;
    const child = makeEntity("ent_child", "四川省医保局");
    const other = makeEntity("ent_other", "口腔医疗机构");
    const r = makeRelationBetween("rel_child", "ent_child", "ent_other");
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_parent", parent],
        ["ent_child", child],
        ["ent_other", other],
      ]),
      relations: new Map([["rel_child", r]]),
    });

    const dg = selectDisplayGraph(store.getState());

    expect(dg.entities.map((e) => e.id).sort()).toEqual(["ent_child", "ent_other"]);
    expect(dg.relations[0]).toMatchObject({ id: "rel_child", src_id: "ent_child" });
  });

  it("ignores postprocess category children that are not otherwise visible", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    const parent = {
      ...makeEntityWithChildren("ent_parent", "政府监管", [
        "ent_other_scene_child",
        "ent_child_with_relation",
        "ent_child_without_relation",
      ]),
      attributes: {
        postprocess_scene_ids: ["sc_1", "sc_2"],
        postprocess_role: "category_parent",
        postprocess_child_ids_by_scene: {
          sc_1: ["ent_child_with_relation", "ent_child_without_relation"],
          sc_2: ["ent_other_scene_child"],
        },
      },
    } as unknown as Entity;
    const childWithRelation = makeEntity("ent_child_with_relation", "四川省医保局");
    const childWithoutRelation = makeEntity("ent_child_without_relation", "成都市医保局");
    const otherSceneChild = makeEntity("ent_other_scene_child", "上海市医保局");
    const other = makeEntity("ent_other", "口腔医疗机构");
    const r = makeRelationBetween("rel_child", "ent_child_with_relation", "ent_other");
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_parent", parent],
        ["ent_child_with_relation", childWithRelation],
        ["ent_child_without_relation", childWithoutRelation],
        ["ent_other_scene_child", otherSceneChild],
        ["ent_other", other],
      ]),
      relations: new Map([["rel_child", r]]),
    });

    const collapsed = selectDisplayGraph(store.getState());
    expect(collapsed.childIdsByParent?.get("ent_parent")).toBeUndefined();
    expect(collapsed.entities.map((e) => e.id).sort()).toEqual([
      "ent_child_with_relation",
      "ent_other",
    ]);
    expect(collapsed.relations[0]).toMatchObject({
      id: "rel_child",
      src_id: "ent_child_with_relation",
    });

    store.setState({ expandedParentIds: new Set(["ent_parent"]) });
    const expanded = selectDisplayGraph(store.getState());
    expect(expanded.entities.map((e) => e.id).sort()).toEqual([
      "ent_child_with_relation",
      "ent_other",
    ]);
    expect(expanded.relations[0]).toMatchObject({
      id: "rel_child",
      src_id: "ent_child_with_relation",
    });
    expect(expanded.containmentEdges).toEqual([]);
  });

  it("keeps a multi-parent child visible when any of its parents is expanded", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    const parentA = {
      ...makeEntityWithChildren("ent_parent_a", "政府监管", ["ent_shared_child"]),
      attributes: {
        postprocess_scene_ids: ["sc_1"],
        postprocess_child_ids_by_scene: { sc_1: ["ent_shared_child"] },
      },
    } as unknown as Entity;
    const parentB = {
      ...makeEntityWithChildren("ent_parent_b", "监管执行机构", ["ent_shared_child"]),
      attributes: {
        postprocess_scene_ids: ["sc_1"],
        postprocess_child_ids_by_scene: { sc_1: ["ent_shared_child"] },
      },
    } as unknown as Entity;
    const child = makeEntity("ent_shared_child", "省级医保局");
    const other = makeEntity("ent_other", "口腔医疗机构");
    const r = makeRelationBetween("rel_child", "ent_shared_child", "ent_other");
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_parent_a", parentA],
        ["ent_parent_b", parentB],
        ["ent_shared_child", child],
        ["ent_other", other],
      ]),
      relations: new Map([["rel_child", r]]),
      expandedParentIds: new Set(["ent_parent_a"]),
    });

    const dg = selectDisplayGraph(store.getState());

    expect(dg.entities.map((e) => e.id).sort()).toEqual([
      "ent_other",
      "ent_parent_a",
      "ent_parent_b",
      "ent_shared_child",
    ]);
    expect(dg.relations[0]).toMatchObject({ id: "rel_child", src_id: "ent_shared_child" });
    expect(dg.containmentEdges).toEqual([
      { parent: "ent_parent_a", child: "ent_shared_child" },
    ]);
  });

  it("keeps collapsed parents inheriting child relations when another parent is expanded", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    const expandedParent = {
      ...makeEntityWithChildren("ent_parent_expanded", "政府监管", ["ent_shared_child"]),
      attributes: {
        postprocess_scene_ids: ["sc_1"],
        postprocess_child_ids_by_scene: { sc_1: ["ent_shared_child"] },
      },
    } as unknown as Entity;
    const collapsedParent = {
      ...makeEntityWithChildren("ent_parent_collapsed", "监管执行机构", ["ent_shared_child"]),
      attributes: {
        postprocess_scene_ids: ["sc_1"],
        postprocess_child_ids_by_scene: { sc_1: ["ent_shared_child"] },
      },
    } as unknown as Entity;
    const child = makeEntity("ent_shared_child", "省级医保局");
    const other = makeEntity("ent_other", "口腔医疗机构");
    const r = makeRelationBetween("rel_child", "ent_shared_child", "ent_other");
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_parent_expanded", expandedParent],
        ["ent_parent_collapsed", collapsedParent],
        ["ent_shared_child", child],
        ["ent_other", other],
      ]),
      relations: new Map([["rel_child", r]]),
      expandedParentIds: new Set(["ent_parent_expanded"]),
    });

    const dg = selectDisplayGraph(store.getState());

    expect(dg.entities.map((e) => e.id).sort()).toEqual([
      "ent_other",
      "ent_parent_collapsed",
      "ent_parent_expanded",
      "ent_shared_child",
    ]);
    expect(dg.relations).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          id: "rel_child",
          src_id: "ent_shared_child",
          dst_id: "ent_other",
        }),
        expect.objectContaining({
          src_id: "ent_parent_collapsed",
          dst_id: "ent_other",
        }),
      ]),
    );
  });

  it("projects expanded child relations onto another collapsed parent", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    const expandedParent = {
      ...makeEntityWithChildren("ent_parent_expanded", "政府监管", ["ent_child_visible"]),
      attributes: {
        postprocess_scene_ids: ["sc_1"],
        postprocess_child_ids_by_scene: { sc_1: ["ent_child_visible"] },
      },
    } as unknown as Entity;
    const collapsedParent = {
      ...makeEntityWithChildren("ent_parent_collapsed", "行业企业", ["ent_child_hidden"]),
      attributes: {
        postprocess_scene_ids: ["sc_1"],
        postprocess_child_ids_by_scene: { sc_1: ["ent_child_hidden"] },
      },
    } as unknown as Entity;
    const visibleChild = makeEntity("ent_child_visible", "国家医保局");
    const hiddenChild = makeEntity("ent_child_hidden", "Straumann");
    const crossChildRelation = makeRelationBetween(
      "rel_cross_child",
      "ent_child_visible",
      "ent_child_hidden",
    );
    const reverseCrossChildRelation = makeRelationBetween(
      "rel_reverse_cross_child",
      "ent_child_hidden",
      "ent_child_visible",
    );
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_parent_expanded", expandedParent],
        ["ent_parent_collapsed", collapsedParent],
        ["ent_child_visible", visibleChild],
        ["ent_child_hidden", hiddenChild],
      ]),
      relations: new Map([
        ["rel_cross_child", crossChildRelation],
        ["rel_reverse_cross_child", reverseCrossChildRelation],
      ]),
      expandedParentIds: new Set(["ent_parent_expanded"]),
    });

    const dg = selectDisplayGraph(store.getState());

    expect(dg.entities.map((e) => e.id).sort()).toEqual([
      "ent_child_visible",
      "ent_parent_collapsed",
      "ent_parent_expanded",
    ]);
    expect(dg.relations).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          id: "rel_cross_child",
          src_id: "ent_child_visible",
          dst_id: "ent_parent_collapsed",
        }),
        expect.objectContaining({
          src_id: "ent_parent_expanded",
          dst_id: "ent_parent_collapsed",
        }),
        expect.objectContaining({
          id: "rel_reverse_cross_child",
          src_id: "ent_parent_collapsed",
          dst_id: "ent_child_visible",
        }),
        expect.objectContaining({
          src_id: "ent_parent_collapsed",
          dst_id: "ent_parent_expanded",
        }),
      ]),
    );
  });

  it("shows child-child and child-parent relations natively after expanding the parent", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    const parent = {
      ...makeEntityWithChildren("ent_parent", "政府监管", ["ent_child_a", "ent_child_b"]),
      attributes: {
        postprocess_scene_ids: ["sc_1"],
        postprocess_child_ids_by_scene: { sc_1: ["ent_child_a", "ent_child_b"] },
      },
    } as unknown as Entity;
    const childA = makeEntity("ent_child_a", "国家医保局");
    const childB = makeEntity("ent_child_b", "省级医保局");
    const siblingRelation = makeRelationBetween("rel_sibling", "ent_child_a", "ent_child_b");
    const parentRelation = makeRelationBetween("rel_parent_child", "ent_parent", "ent_child_a");
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_parent", parent],
        ["ent_child_a", childA],
        ["ent_child_b", childB],
      ]),
      relations: new Map([
        ["rel_sibling", siblingRelation],
        ["rel_parent_child", parentRelation],
      ]),
      expandedParentIds: new Set(["ent_parent"]),
    });

    const dg = selectDisplayGraph(store.getState());

    expect(dg.entities.map((e) => e.id).sort()).toEqual([
      "ent_child_a",
      "ent_child_b",
      "ent_parent",
    ]);
    expect(dg.relations).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          id: "rel_sibling",
          src_id: "ent_child_a",
          dst_id: "ent_child_b",
        }),
        expect.objectContaining({
          id: "rel_parent_child",
          src_id: "ent_parent",
          dst_id: "ent_child_a",
        }),
      ]),
    );
  });

  it("hides children of a collapsed parent and reroutes their relations", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    const parent = makeEntityWithChildren("ent_parent", "三甲医院", ["ent_child"]);
    const child = makeEntity("ent_child", "宣武医院");
    const other = makeEntity("ent_other", "国家医保局");
    // r1: parent ↔ other (native edge on parent)
    // r2: child ↔ other (will be rerouted to parent when child is collapsed)
    const r1 = makeRelationBetween("rel_parent", "ent_parent", "ent_other");
    const r2 = makeRelationBetween("rel_child", "ent_child", "ent_other");
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_parent", parent],
        ["ent_child", child],
        ["ent_other", other],
      ]),
      relations: new Map([
        ["rel_parent", r1],
        ["rel_child", r2],
      ]),
    });

    const dg = selectDisplayGraph(store.getState());
    const ids = dg.entities.map((e) => e.id).sort();
    expect(ids).toEqual(["ent_other", "ent_parent"]); // child hidden
    // Both relations show up; the child's relation has been rewritten
    // src=ent_parent (inheritance).
    const rerouted = dg.relations.find((r) => r.id === "rel_child");
    expect(rerouted?.src_id).toBe("ent_parent");
    expect(rerouted?.dst_id).toBe("ent_other");
    // Containment edges: none while collapsed.
    expect(dg.containmentEdges).toEqual([]);
  });

  it("expanded parent reveals children + emits containment edge", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    const parent = makeEntityWithChildren("ent_parent", "三甲医院", ["ent_child"]);
    const child = makeEntity("ent_child", "宣武医院");
    const other = makeEntity("ent_other", "国家医保局");
    const r1 = makeRelationBetween("rel_child", "ent_child", "ent_other");
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_parent", parent],
        ["ent_child", child],
        ["ent_other", other],
      ]),
      relations: new Map([["rel_child", r1]]),
      expandedParentIds: new Set(["ent_parent"]),
      // recently created so the parent shows even though it has no native relation
      recentlyCreatedEntityIds: new Set(["ent_parent"]),
    });

    const dg = selectDisplayGraph(store.getState());
    const ids = dg.entities.map((e) => e.id).sort();
    expect(ids).toEqual(["ent_child", "ent_other", "ent_parent"]);
    // Child's relation is NOT rerouted while expanded.
    const native = dg.relations.find((r) => r.id === "rel_child");
    expect(native?.src_id).toBe("ent_child");
    expect(dg.containmentEdges).toEqual([{ parent: "ent_parent", child: "ent_child" }]);
  });

  it("drops sibling-to-sibling relation that becomes a self-loop after rerouting", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    const parent = makeEntityWithChildren("ent_parent", "三甲医院", ["ent_a", "ent_b"]);
    const childA = makeEntity("ent_a", "宣武医院");
    const childB = makeEntity("ent_b", "北医三院");
    const other = makeEntity("ent_other", "国家医保局");
    // sibling-to-sibling relation: collapses to parent↔parent → drop.
    const sibling = makeRelationBetween("rel_sibling", "ent_a", "ent_b");
    // Need at least one parent-visible relation to keep parent in base set.
    const anchor = makeRelationBetween("rel_anchor", "ent_parent", "ent_other");
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_parent", parent],
        ["ent_a", childA],
        ["ent_b", childB],
        ["ent_other", other],
      ]),
      relations: new Map([
        ["rel_sibling", sibling],
        ["rel_anchor", anchor],
      ]),
    });

    const dg = selectDisplayGraph(store.getState());
    const relIds = dg.relations.map((r) => r.id).sort();
    expect(relIds).toEqual(["rel_anchor"]);
  });

  it("child is shown normally when parent is not in current scene visibility", async () => {
    const { selectDisplayGraph } = await import("../selectors");
    const store = createPolicyGraphStore(fakeClient());
    // Parent exists in store but has NO relation in this scene and is
    // not recently created — base visible set excludes it. The child
    // therefore has no parent to hide under.
    const parent = makeEntityWithChildren("ent_parent", "三甲医院", ["ent_child"]);
    const child = makeEntity("ent_child", "宣武医院");
    const other = makeEntity("ent_other", "国家医保局");
    const r = makeRelationBetween("rel_child", "ent_child", "ent_other");
    store.setState({
      activeSceneId: "sc_1",
      entities: new Map([
        ["ent_parent", parent],
        ["ent_child", child],
        ["ent_other", other],
      ]),
      relations: new Map([["rel_child", r]]),
    });

    const dg = selectDisplayGraph(store.getState());
    const ids = dg.entities.map((e) => e.id).sort();
    expect(ids).toEqual(["ent_child", "ent_other"]);
    // Relation stays as-is.
    const native = dg.relations.find((r) => r.id === "rel_child");
    expect(native?.src_id).toBe("ent_child");
  });
});

describe("policyGraphStore — applyAgentDraftEvent (scene isolation)", () => {
  it("drops a draft_entity_added event whose session id doesn't match the active draft session", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.setState({ agentDraftSessionId: "sess_active" });
    store.getState().applyAgentDraftEvent({
      type: "draft_entity_added",
      id: "ent_stale",
      label: "stale",
      actor_type: "other",
      description_short: null,
      aliases: [],
      attributes: {},
      tags: [],
      draft_session_id: "sess_OTHER",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);

    const s = store.getState();
    expect(s.entities.has("ent_stale")).toBe(false);
    expect(s.draftEntityIds.has("ent_stale")).toBe(false);
  });

  it("applies a draft_entity_added event whose session matches the active draft session", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.setState({ agentDraftSessionId: "sess_active" });
    store.getState().applyAgentDraftEvent({
      type: "draft_entity_added",
      id: "ent_ok",
      label: "ok",
      actor_type: "other",
      description_short: null,
      aliases: [],
      attributes: {},
      tags: [],
      draft_session_id: "sess_active",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);

    const s = store.getState();
    expect(s.entities.has("ent_ok")).toBe(true);
    expect(s.draftEntityIds.has("ent_ok")).toBe(true);
  });

  it("still accepts events when the store has no active draft session yet (initial hydration path)", () => {
    const store = createPolicyGraphStore(fakeClient());
    // agentDraftSessionId is null — hydration replay should still land.
    store.getState().applyAgentDraftEvent({
      type: "draft_entity_added",
      id: "ent_hydrate",
      label: "hydrate",
      actor_type: "other",
      description_short: null,
      aliases: [],
      attributes: {},
      tags: [],
      draft_session_id: "sess_anything",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);

    expect(store.getState().entities.has("ent_hydrate")).toBe(true);
  });
});

describe("policyGraphStore — applyAgentDraftEvent (hydration replay)", () => {
  // The /drafts/items endpoint replays draft rows as the same SSE
  // events that fired during the live turn. Verify the reducer ends
  // up with identical store state to a session that just authored
  // those drafts in real-time.

  it("draft_entity_added inserts the row + marks the id as draft", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.getState().applyAgentDraftEvent({
      type: "draft_entity_added",
      id: "ent_x",
      label: "TPA",
      actor_type: "intermediary",
      description_short: null,
      aliases: [],
      attributes: {},
      tags: [],
      draft_session_id: "sess_1",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);

    const s = store.getState();
    expect(s.entities.has("ent_x")).toBe(true);
    expect(s.draftEntityIds.has("ent_x")).toBe(true);
    expect(s.replacedEntityIds.size).toBe(0);
  });

  it("draft_entity_updated with draft_replaces_id moves original into replacedIds", () => {
    const store = createPolicyGraphStore(fakeClient());
    // Seed a committed entity that the draft is going to replace.
    const original = makeEntity("ent_orig", "甲方");
    store.setState({ entities: new Map([["ent_orig", original]]) });

    store.getState().applyAgentDraftEvent({
      type: "draft_entity_updated",
      id: "ent_draft",
      label: "甲方 V2",
      actor_type: "payer",
      description_short: null,
      aliases: [],
      attributes: {},
      tags: [],
      draft_session_id: "sess_1",
      draft_replaces_id: "ent_orig",
      draft_pending_delete: false,
    } as never);

    const s = store.getState();
    expect(s.entities.has("ent_draft")).toBe(true);
    expect(s.draftEntityIds.has("ent_draft")).toBe(true);
    expect(s.replacedEntityIds.has("ent_orig")).toBe(true);
  });

  it("draft_entity_deleted on a committed id tombstones the original", () => {
    const store = createPolicyGraphStore(fakeClient());
    const committed = makeEntity("ent_committed", "Z");
    store.setState({ entities: new Map([["ent_committed", committed]]) });

    store.getState().applyAgentDraftEvent({
      type: "draft_entity_deleted",
      id: "ent_committed",
    } as never);

    const s = store.getState();
    // The row stays in the underlying Map (selectors filter it); only
    // the tombstone bookkeeping changes. Hydrating a tombstone must
    // key on the ORIGINAL id, never the draft's own id.
    expect(s.tombstonedEntityIds.has("ent_committed")).toBe(true);
    expect(s.entities.has("ent_committed")).toBe(true);
  });

  it("replays a 4-event hydration into the same state as a live turn", () => {
    // Simulates the ordered events returned by /drafts/items: two
    // pure-add entities, one replacement on a committed entity, one
    // pure-add relation between the two new entities.
    const store = createPolicyGraphStore(fakeClient());
    store.setState({
      entities: new Map([["ent_old", makeEntity("ent_old", "甲方")]]),
    });

    const apply = store.getState().applyAgentDraftEvent;
    apply({
      type: "draft_entity_added",
      id: "ent_a",
      label: "新增 1",
      actor_type: "other",
      description_short: null,
      aliases: [],
      attributes: {},
      tags: [],
      draft_session_id: "sess_1",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);
    apply({
      type: "draft_entity_added",
      id: "ent_b",
      label: "新增 2",
      actor_type: "other",
      description_short: null,
      aliases: [],
      attributes: {},
      tags: [],
      draft_session_id: "sess_1",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);
    apply({
      type: "draft_entity_updated",
      id: "ent_old_v2",
      label: "甲方 V2",
      actor_type: "payer",
      description_short: null,
      aliases: [],
      attributes: {},
      tags: [],
      draft_session_id: "sess_1",
      draft_replaces_id: "ent_old",
      draft_pending_delete: false,
    } as never);
    apply({
      type: "draft_relation_added",
      id: "rel_x",
      label: "串联",
      interaction_type: "information_flow",
      direction: "directed",
      src_id: "ent_a",
      src_label: "新增 1",
      dst_id: "ent_b",
      dst_label: "新增 2",
      scene_ids: ["sc_1"],
      description_short: null,
      attributes: {},
      tags: [],
      draft_session_id: "sess_1",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);

    const s = store.getState();
    expect(s.draftEntityIds.size).toBe(3); // ent_a + ent_b + ent_old_v2
    expect(s.draftRelationIds.size).toBe(1);
    expect(s.replacedEntityIds.has("ent_old")).toBe(true);
    expect(s.entities.has("ent_a")).toBe(true);
    expect(s.entities.has("ent_b")).toBe(true);
    expect(s.entities.has("ent_old_v2")).toBe(true);
  });
});

// Bug fix: previously the store no-op'd draft_issue_* / draft_solution_*
// events, so upsert_solution / upsert_issue tools created drafts the chat
// panel could neither count nor commit. The sandbox bar stayed hidden
// because `draftCount` only summed entity/relation/group ids.
describe("policyGraphStore — draft_issue / draft_solution tracking", () => {
  it("draft_issue_added marks the id as a draft issue", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.getState().applyAgentDraftEvent({
      type: "draft_issue_added",
      id: "iss_x",
      label: "保司无法直接结算",
      severity: "high",
      status: "open",
      description: null,
      anchored_entity_ids: [],
      anchored_relation_ids: [],
      resolution_notes: null,
      scene_id: "sc_1",
      draft_session_id: "sess_1",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);

    const s = store.getState();
    expect(s.draftIssueIds.has("iss_x")).toBe(true);
    expect(s.replacedIssueIds.size).toBe(0);
  });

  it("draft_issue_updated with draft_replaces_id moves original into replacedIssueIds", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.getState().applyAgentDraftEvent({
      type: "draft_issue_updated",
      id: "iss_draft",
      label: "改写后的问题",
      severity: "medium",
      status: "open",
      description: null,
      anchored_entity_ids: [],
      anchored_relation_ids: [],
      resolution_notes: null,
      scene_id: "sc_1",
      draft_session_id: "sess_1",
      draft_replaces_id: "iss_orig",
      draft_pending_delete: false,
    } as never);

    const s = store.getState();
    expect(s.draftIssueIds.has("iss_draft")).toBe(true);
    expect(s.replacedIssueIds.has("iss_orig")).toBe(true);
  });

  it("draft_solution_added marks the id as a draft solution", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.getState().applyAgentDraftEvent({
      type: "draft_solution_added",
      id: "sol_x",
      issue_id: "iss_parent",
      label: "试点上海",
      description: null,
      status: "proposed",
      draft_session_id: "sess_1",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);

    const s = store.getState();
    expect(s.draftSolutionIds.has("sol_x")).toBe(true);
    expect(s.draftSolutionById.get("sol_x")?.label).toBe("试点上海");
  });

  it("draft_solution_deleted on a draft id drops the draft", () => {
    const store = createPolicyGraphStore(fakeClient());
    const apply = store.getState().applyAgentDraftEvent;
    apply({
      type: "draft_solution_added",
      id: "sol_draft",
      issue_id: "iss_parent",
      label: "草稿方案",
      description: null,
      status: "proposed",
      draft_session_id: "sess_1",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);
    expect(store.getState().draftSolutionIds.has("sol_draft")).toBe(true);
    apply({ type: "draft_solution_deleted", id: "sol_draft" } as never);
    const s = store.getState();
    expect(s.draftSolutionIds.has("sol_draft")).toBe(false);
    expect(s.draftSolutionById.has("sol_draft")).toBe(false);
    expect(s.tombstonedSolutionIds.size).toBe(0);
  });

  it("draft_solution_deleted on a committed id tombstones the original", () => {
    const store = createPolicyGraphStore(fakeClient());
    store.getState().applyAgentDraftEvent({
      type: "draft_solution_deleted",
      id: "sol_committed",
    } as never);

    const s = store.getState();
    expect(s.tombstonedSolutionIds.has("sol_committed")).toBe(true);
  });

  it("setAgentDraftSession resets issue + solution draft tracking", () => {
    const store = createPolicyGraphStore(fakeClient());
    const apply = store.getState().applyAgentDraftEvent;
    apply({
      type: "draft_issue_added",
      id: "iss_x",
      label: "x",
      severity: "low",
      status: "open",
      description: null,
      anchored_entity_ids: [],
      anchored_relation_ids: [],
      resolution_notes: null,
      scene_id: "sc_1",
      draft_session_id: "sess_1",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);
    apply({
      type: "draft_solution_added",
      id: "sol_x",
      issue_id: "iss_x",
      label: "y",
      description: null,
      status: "proposed",
      draft_session_id: "sess_1",
      draft_replaces_id: null,
      draft_pending_delete: false,
    } as never);
    expect(store.getState().draftIssueIds.size).toBe(1);
    expect(store.getState().draftSolutionIds.size).toBe(1);

    store.getState().setAgentDraftSession("sess_2");
    const s = store.getState();
    expect(s.draftIssueIds.size).toBe(0);
    expect(s.draftSolutionIds.size).toBe(0);
    expect(s.draftSolutionById.size).toBe(0);
    expect(s.tombstonedIssueIds.size).toBe(0);
    expect(s.tombstonedSolutionIds.size).toBe(0);
  });
});
