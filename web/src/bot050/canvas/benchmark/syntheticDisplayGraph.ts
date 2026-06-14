import type { DisplayGraph } from "../../store/selectors";
import type { Entity, Relation } from "../../store/types";

const ISO = "2026-01-01T00:00:00Z";

/** Deterministic PRNG for reproducible benchmark graphs (Mulberry32). */
function mulberry32(seed: number): () => number {
  let t = seed >>> 0;
  return () => {
    t += 0x6d2b79f5;
    let x = Math.imul(t ^ (t >>> 15), 1 | t);
    x ^= x + Math.imul(x ^ (x >>> 7), 61 | x);
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

function syntheticEntity(id: string, label: string): Entity {
  return {
    id,
    label,
    node_kind: "actor",
    actor_type: "payer",
    description_short: null,
    aliases: [],
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: ISO,
    updated_at: ISO,
  };
}

function syntheticRelation(
  id: string,
  src_id: string,
  dst_id: string,
  sceneId: string,
): Relation {
  return {
    id,
    src_id,
    dst_id,
    scene_ids: [sceneId],
    label: "bench",
    interaction_type: "money_flow",
    direction: "directed",
    description_short: null,
    source_refs: [],
    created_via: "manual",
    schema_version: 1,
    attributes: {},
    tags: [],
    extra: {},
    created_at: ISO,
    updated_at: ISO,
  };
}

export type BenchmarkPreset = "small" | "medium" | "large";

/** Preset sizes aligned with CANVAS_WEBGL_MIGRATION_PLAN.md §5 Phase 0. */
export const BENCHMARK_PRESETS: Record<
  BenchmarkPreset,
  { nodeCount: number; relationCount: number }
> = {
  small: { nodeCount: 50, relationCount: 80 },
  medium: { nodeCount: 200, relationCount: 300 },
  large: { nodeCount: 500, relationCount: 800 },
};

export interface SyntheticDisplayGraphOptions {
  nodeCount: number;
  relationCount: number;
  /** Scene id stamped on every relation (selectors use scene_ids). */
  sceneId?: string;
  /** RNG seed for edge wiring (default 1). */
  seed?: number;
}

/**
 * Builds a {@link DisplayGraph} with no containment / collapse — for canvas
 * engine spikes and performance fixtures without DuckDB.
 */
export function buildSyntheticDisplayGraph(
  options: SyntheticDisplayGraphOptions,
): DisplayGraph {
  const sceneId = options.sceneId ?? "bench_scene";
  const seed = options.seed ?? 1;
  const { nodeCount, relationCount } = options;
  if (nodeCount < 1) {
    throw new Error("buildSyntheticDisplayGraph: nodeCount must be >= 1");
  }

  const entities: Entity[] = Array.from({ length: nodeCount }, (_, i) =>
    syntheticEntity(`bench_${i}`, `Bench ${i}`),
  );
  const idAt = (i: number) => `bench_${i}`;

  const relations: Relation[] = [];
  const seen = new Set<string>();
  const key = (a: string, b: string) => `${a}\0${b}`;

  let relIndex = 0;
  const pushEdge = (src: string, dst: string) => {
    if (src === dst) return;
    const k = key(src, dst);
    if (seen.has(k)) return;
    seen.add(k);
    relations.push(
      syntheticRelation(`bench_rel_${relIndex++}`, src, dst, sceneId),
    );
  };

  // Backbone ring so the graph stays connected.
  for (let i = 0; i < nodeCount; i++) {
    pushEdge(idAt(i), idAt((i + 1) % nodeCount));
  }

  const rand = mulberry32(seed);
  let guard = 0;
  const maxGuard = relationCount * 20;
  while (relations.length < relationCount && guard++ < maxGuard) {
    const a = Math.floor(rand() * nodeCount);
    let b = Math.floor(rand() * nodeCount);
    if (b === a) b = (b + 1) % nodeCount;
    pushEdge(idAt(a), idAt(b));
  }

  return {
    entities,
    relations,
    containmentEdges: [],
    childToParent: new Map(),
  };
}

export function buildSyntheticDisplayGraphFromPreset(
  preset: BenchmarkPreset,
  seed?: number,
): DisplayGraph {
  const { nodeCount, relationCount } = BENCHMARK_PRESETS[preset];
  return buildSyntheticDisplayGraph({ nodeCount, relationCount, seed });
}
