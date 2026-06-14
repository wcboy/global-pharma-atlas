import { describe, expect, it } from "vitest";
import type {
  Entity,
  Group,
  Issue,
  Relation,
  SceneListItem,
} from "../../store/types";
import {
  buildSnapshotFilename,
  buildSnapshotJsonPayload,
  type SnapshotInputs,
} from "../snapshotExports";

function makeEntity(over: Partial<Entity> = {}): Entity {
  return {
    id: "e1",
    label: "公立医院",
    node_kind: "actor",
    actor_type: "hospital",
    aliases: [],
    source_refs: ["doc-1"],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    ...over,
  } as Entity;
}

function makeRelation(over: Partial<Relation> = {}): Relation {
  return {
    id: "r1",
    src_id: "e1",
    dst_id: "e2",
    scene_ids: ["scene-A"],
    label: "采购",
    interaction_type: "procurement",
    direction: "directed",
    source_refs: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    ...over,
  } as Relation;
}

function makeIssue(over: Partial<Issue> = {}): Issue {
  return {
    id: "i1",
    scene_id: "scene-A",
    label: "议价能力不对称",
    severity: "high",
    status: "open",
    anchored_entity_ids: ["e1"],
    anchored_relation_ids: ["r1"],
    source_doc_ids: ["doc-1"],
    source_refs: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    ...over,
  } as Issue;
}

function makeGroup(over: Partial<Group> = {}): Group {
  return {
    id: "g1",
    label: "需方阵营",
    member_node_ids: ["e1"],
    scene_ids: ["scene-A"],
    semantic_type: "process",
    source_refs: [],
    created_via: "manual",
    attributes: {},
    tags: [],
    extra: {},
    ...over,
  } as Group;
}

function makeScene(over: Partial<SceneListItem> = {}): SceneListItem {
  return {
    id: "scene-A",
    name: "牙科种植体集采",
    attributes: {},
    tags: [],
    extra: {},
    schema_version: 1,
    created_at: "2026-05-13T00:00:00Z",
    updated_at: "2026-05-13T00:00:00Z",
    entity_count: 1,
    ...over,
  } as SceneListItem;
}

describe("buildSnapshotFilename", () => {
  const fixedNow = new Date("2026-05-13T22:07:00");

  it("uses scene id, engine, and YYYYMMDD-HHmm stamp", () => {
    const name = buildSnapshotFilename(
      "png",
      { engine: "sigma", activeSceneId: "scene-A" },
      fixedNow,
    );
    expect(name).toBe("scene-A_sigma_20260513-2207.png");
  });

  it("slugs unsafe characters in scene id", () => {
    const name = buildSnapshotFilename(
      "svg",
      { engine: "xyflow", activeSceneId: "scene/with spaces" },
      fixedNow,
    );
    expect(name).toBe("scene_with_spaces_xyflow_20260513-2207.svg");
  });

  it("falls back to 'no-scene' when no scene is active", () => {
    const name = buildSnapshotFilename(
      "json",
      { engine: "sigma", activeSceneId: null },
      fixedNow,
    );
    expect(name).toBe("no-scene_sigma_20260513-2207.json");
  });

  it("zero-pads single-digit month / day / hour / minute", () => {
    const name = buildSnapshotFilename(
      "png",
      { engine: "sigma", activeSceneId: "x" },
      new Date("2026-01-02T03:04:00"),
    );
    expect(name).toBe("x_sigma_20260102-0304.png");
  });
});

describe("buildSnapshotJsonPayload", () => {
  const baseInputs = (): SnapshotInputs => ({
    engine: "sigma",
    activeSceneId: "scene-A",
    scenes: [makeScene()],
    entities: new Map([["e1", makeEntity()]]),
    relations: new Map([["r1", makeRelation()]]),
    issues: new Map([["i1", makeIssue()]]),
    groups: new Map([["g1", makeGroup()]]),
  });

  it("records scene id + name from the scenes list", () => {
    const payload = buildSnapshotJsonPayload(baseInputs(), new Date("2026-05-13T22:07:00Z"));
    expect(payload.scene).toEqual({ id: "scene-A", name: "牙科种植体集采" });
    expect(payload.engine).toBe("sigma");
    expect(payload.exported_at).toBe("2026-05-13T22:07:00.000Z");
    expect(payload.format_version).toBe(1);
  });

  it("dumps all four maps as arrays with counts that match", () => {
    const payload = buildSnapshotJsonPayload(baseInputs());
    expect(payload.counts).toEqual({ entities: 1, relations: 1, issues: 1, groups: 1 });
    expect(payload.entities.map((e) => e.id)).toEqual(["e1"]);
    expect(payload.relations.map((r) => r.id)).toEqual(["r1"]);
    expect(payload.issues.map((i) => i.id)).toEqual(["i1"]);
    expect(payload.groups.map((g) => g.id)).toEqual(["g1"]);
  });

  it("falls back to null scene name when activeSceneId is not in scenes", () => {
    const inputs = baseInputs();
    inputs.activeSceneId = "scene-missing";
    const payload = buildSnapshotJsonPayload(inputs);
    expect(payload.scene).toEqual({ id: "scene-missing", name: null });
  });

  it("emits null scene when no scene is active", () => {
    const inputs = baseInputs();
    inputs.activeSceneId = null;
    const payload = buildSnapshotJsonPayload(inputs);
    expect(payload.scene).toEqual({ id: null, name: null });
  });
});
