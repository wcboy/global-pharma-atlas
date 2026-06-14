import { toPng, toSvg } from "html-to-image";
import type {
  Entity,
  Group,
  Issue,
  Relation,
  SceneListItem,
} from "../store/types";
import type { CanvasEngineId } from "./graphRenderModel";

export type SnapshotFormat = "png" | "svg" | "json";

export interface SnapshotJsonPayload {
  format_version: 1;
  exported_at: string;
  scene: { id: string | null; name: string | null };
  engine: CanvasEngineId;
  counts: {
    entities: number;
    relations: number;
    issues: number;
    groups: number;
  };
  entities: Entity[];
  relations: Relation[];
  issues: Issue[];
  groups: Group[];
}

export interface SnapshotInputs {
  engine: CanvasEngineId;
  activeSceneId: string | null;
  scenes: readonly SceneListItem[];
  entities: ReadonlyMap<string, Entity>;
  relations: ReadonlyMap<string, Relation>;
  issues: ReadonlyMap<string, Issue>;
  groups: ReadonlyMap<string, Group>;
}

const CANVAS_DATA_TESTID: Record<CanvasEngineId, string> = {
  sigma: "sigma-policy-graph",
  xyflow: "policy-graph-canvas",
};

export function buildSnapshotFilename(
  format: SnapshotFormat,
  inputs: Pick<SnapshotInputs, "engine" | "activeSceneId">,
  now: Date = new Date(),
): string {
  const sceneSlug = inputs.activeSceneId
    ? inputs.activeSceneId.replace(/[^A-Za-z0-9_-]+/g, "_")
    : "no-scene";
  const pad = (n: number) => n.toString().padStart(2, "0");
  const stamp =
    `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}` +
    `-${pad(now.getHours())}${pad(now.getMinutes())}`;
  return `${sceneSlug}_${inputs.engine}_${stamp}.${format}`;
}

/**
 * Store maps are scene-scoped (loadSceneGraph + loadIssuesForScene re-fill
 * on every scene switch), so we dump them as-is without an extra scene
 * filter. The `scene` field in the payload records which scene this
 * snapshot belongs to so a reader can verify post-hoc.
 */
export function buildSnapshotJsonPayload(
  inputs: SnapshotInputs,
  now: Date = new Date(),
): SnapshotJsonPayload {
  const scene = inputs.activeSceneId
    ? inputs.scenes.find((s) => s.id === inputs.activeSceneId)
    : undefined;
  const entities = Array.from(inputs.entities.values());
  const relations = Array.from(inputs.relations.values());
  const issues = Array.from(inputs.issues.values());
  const groups = Array.from(inputs.groups.values());
  return {
    format_version: 1,
    exported_at: now.toISOString(),
    scene: { id: inputs.activeSceneId, name: scene?.name ?? null },
    engine: inputs.engine,
    counts: {
      entities: entities.length,
      relations: relations.length,
      issues: issues.length,
      groups: groups.length,
    },
    entities,
    relations,
    issues,
    groups,
  };
}

function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  try {
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    a.remove();
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

function triggerDataUrlDownload(dataUrl: string, filename: string): void {
  const a = document.createElement("a");
  a.href = dataUrl;
  a.download = filename;
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

export function downloadSnapshotJson(
  inputs: SnapshotInputs,
  now: Date = new Date(),
): void {
  const payload = buildSnapshotJsonPayload(inputs, now);
  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: "application/json",
  });
  triggerBlobDownload(blob, buildSnapshotFilename("json", inputs, now));
}

function resolveCanvasNode(engine: CanvasEngineId): HTMLElement | null {
  return document.querySelector<HTMLElement>(
    `[data-testid="${CANVAS_DATA_TESTID[engine]}"]`,
  );
}

export class SnapshotCanvasNotFoundError extends Error {
  constructor(engine: CanvasEngineId) {
    super(
      `Canvas root (data-testid=${CANVAS_DATA_TESTID[engine]}) not mounted.`,
    );
    this.name = "SnapshotCanvasNotFoundError";
  }
}

export async function downloadSnapshotPng(
  inputs: Pick<SnapshotInputs, "engine" | "activeSceneId">,
  now: Date = new Date(),
): Promise<void> {
  const node = resolveCanvasNode(inputs.engine);
  if (!node) throw new SnapshotCanvasNotFoundError(inputs.engine);
  const dataUrl = await toPng(node, { cacheBust: true, pixelRatio: 2 });
  triggerDataUrlDownload(dataUrl, buildSnapshotFilename("png", inputs, now));
}

export async function downloadSnapshotSvg(
  inputs: Pick<SnapshotInputs, "engine" | "activeSceneId">,
  now: Date = new Date(),
): Promise<void> {
  const node = resolveCanvasNode(inputs.engine);
  if (!node) throw new SnapshotCanvasNotFoundError(inputs.engine);
  const dataUrl = await toSvg(node, { cacheBust: true });
  triggerDataUrlDownload(dataUrl, buildSnapshotFilename("svg", inputs, now));
}
