import dagre from "dagre";
import type { Edge, Node } from "@xyflow/react";

/** Auto-layout mode for the policy graph toolbar. */
export type LayoutStrategy = "cluster" | "network_density" | "circle";

export const LAYOUT_NODE_WIDTH = 208;
export const LAYOUT_NODE_HEIGHT = 110;

/** Height used for React Flow visibility / bounds (cards can grow with text). */
export const VIEWPORT_NODE_HEIGHT = LAYOUT_NODE_HEIGHT + 72;

/**
 * Canonical column order for the clustered layout.
 *
 * NodeKind refactor — non-actor nodes (`instrument` / `platform`) cluster
 * by their NodeKind value rather than by actor_type. The composite key
 * for grouping is therefore "actor:<actor_type>" for actors and just
 * "<node_kind>" for non-actors. Columns appear left-to-right in this
 * fixed order; unknown values append after, sorted alphabetically for
 * determinism.
 */
export const ACTOR_TYPE_COLUMN_ORDER: readonly string[] = [
  "government",
  "association",
  "payer",
  "supplier",
  "provider",
  "platform",
  "intermediary",
  "patient",
  "charity",
  "media",
  "instrument",
  "other",
] as const;

/**
 * Bucket key for clusteredLayout. Actors group on actor_type; non-actor
 * nodes group on node_kind (so instrument and platform get their own
 * dedicated columns rather than collapsing into 'other').
 */
function clusterKeyFor(
  nodeKind: string | null | undefined,
  actorType: string | null | undefined,
): string {
  if (nodeKind === "instrument" || nodeKind === "platform") return nodeKind;
  return actorType ?? "other";
}

const CLUSTER_COLUMN_GAP = 96;
const CLUSTER_ROW_GAP = 48;
const CLUSTER_MARGIN = 24;

export interface ClusteredLayoutOptions {
  containmentPairs?: readonly { parent: string; child: string }[];
}

export interface CircularLayoutOptions {
  /** First node angle in radians. Defaults to 12 o'clock. */
  startAngle?: number;
  containmentPairs?: readonly { parent: string; child: string }[];
}

export interface DagreOptions {
  direction?: "LR" | "TB" | "RL" | "BT";
  nodeSep?: number;
  rankSep?: number;
}

export function dagreLayout<
  NData extends Record<string, unknown>,
  EData extends Record<string, unknown>,
>(
  nodes: Node<NData>[],
  edges: Edge<EData>[],
  options: DagreOptions = {},
): Node<NData>[] {
  if (nodes.length === 0) return nodes;

  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({
    rankdir: options.direction ?? "LR",
    nodesep: options.nodeSep ?? 60,
    ranksep: options.rankSep ?? 140,
    marginx: 20,
    marginy: 20,
  });

  nodes.forEach((n) =>
    g.setNode(n.id, { width: LAYOUT_NODE_WIDTH, height: VIEWPORT_NODE_HEIGHT }),
  );
  edges.forEach((e) => {
    if (g.hasNode(e.source) && g.hasNode(e.target)) g.setEdge(e.source, e.target);
  });

  dagre.layout(g);

  return nodes.map((n) => {
    const pos = g.node(n.id);
    return {
      ...n,
      position: {
        x: pos.x - LAYOUT_NODE_WIDTH / 2,
        y: pos.y - VIEWPORT_NODE_HEIGHT / 2,
      },
    };
  });
}

/**
 * Cluster nodes by actor_type into columns.
 *
 * Each actor_type becomes one vertical column; columns are ordered
 * left-to-right per `ACTOR_TYPE_COLUMN_ORDER`. Within a column, nodes
 * are listed in the order they appear in the input (typically the
 * server's row order). Nodes whose `data.entity.actor_type` is unknown
 * fall into a tail of alphabetically-sorted columns.
 *
 * Defaults to this layout instead of dagre because the user explicitly
 * wants type-clarity over edge-clarity — dagre minimises edge crossings
 * but mixes types per column when relations cross categories.
 *
 * Returned nodes carry positions in the same coordinate space as the
 * other layout helpers (origin top-left). Saved per-node positions still
 * win via `applySavedPositions`, so user drags survive a reload.
 *
 * Expanded sub-entities are not allowed to create their own type columns:
 * the expanded parent keeps its actor_type-grid coordinate, and visible
 * children stack downward below it. Later rows in the same column move down
 * only as much as needed to keep the column readable.
 */
export function clusteredLayout<
  NData extends {
    entity?: {
      actor_type?: string | null;
      node_kind?: string | null;
    };
  },
>(nodes: Node<NData>[], options: ClusteredLayoutOptions = {}): Node<NData>[] {
  if (nodes.length === 0) return nodes;

  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const parentToVisibleChildren = new Map<string, Node<NData>[]>();
  const childToLayoutParent = new Map<string, string>();
  for (const pair of options.containmentPairs ?? []) {
    if (pair.parent === pair.child) continue;
    const parent = nodeById.get(pair.parent);
    const child = nodeById.get(pair.child);
    if (!parent || !child || childToLayoutParent.has(pair.child)) continue;
    childToLayoutParent.set(pair.child, pair.parent);
    const children = parentToVisibleChildren.get(pair.parent) ?? [];
    children.push(child);
    parentToVisibleChildren.set(pair.parent, children);
  }

  const grouped = new Map<string, Node<NData>[]>();
  for (const node of nodes) {
    if (childToLayoutParent.has(node.id)) continue;
    const key = clusterKeyFor(
      node.data?.entity?.node_kind,
      node.data?.entity?.actor_type,
    );
    const list = grouped.get(key);
    if (list) list.push(node);
    else grouped.set(key, [node]);
  }

  const knownColumns = ACTOR_TYPE_COLUMN_ORDER.filter((t) => grouped.has(t));
  const unknownColumns = Array.from(grouped.keys())
    .filter((t) => !ACTOR_TYPE_COLUMN_ORDER.includes(t))
    .sort();
  const columns = [...knownColumns, ...unknownColumns];

  const colWidth = LAYOUT_NODE_WIDTH + CLUSTER_COLUMN_GAP;
  /** Match {@link VIEWPORT_NODE_HEIGHT} so Sigma HTML cards / RF nodes do not overlap vertically. */
  const rowHeight = VIEWPORT_NODE_HEIGHT + CLUSTER_ROW_GAP;
  const positioned: Node<NData>[] = [];
  columns.forEach((type, colIdx) => {
    const list = grouped.get(type) ?? [];
    let rowCursor = 0;
    list.forEach((node) => {
      const parentPosition = {
        x: CLUSTER_MARGIN + colIdx * colWidth,
        y: CLUSTER_MARGIN + rowCursor * rowHeight,
      };
      const visibleChildren = parentToVisibleChildren.get(node.id) ?? [];
      positioned.push({
        ...node,
        position: parentPosition,
      });
      visibleChildren.forEach((child, childIdx) => {
        positioned.push({
          ...child,
          position: downwardChildPosition(parentPosition, childIdx, rowHeight),
        });
      });
      rowCursor += 1 + visibleChildren.length;
    });
  });

  return positioned;
}

/** Mulberry32 PRNG — deterministic from integer seed (tests + stable replays). */
export function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Hash scene + graph identity + layout nonce so each「关系密度整理」click
 * gets a fresh random field, while identical inputs replay the same layout.
 */
export function layoutRngSeed(
  sceneId: string,
  layoutNonce: number,
  sortedNodeIds: readonly string[],
): number {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < sceneId.length; i++) {
    h ^= sceneId.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  h ^= layoutNonce * 2654435769;
  h = Math.imul(h, 1597334677) >>> 0;
  for (const id of sortedNodeIds) {
    for (let i = 0; i < id.length; i++) {
      h ^= id.charCodeAt(i);
      h = Math.imul(h, 16777619) >>> 0;
    }
  }
  return h >>> 0;
}

/** Minimum clear gap between node card rectangles (policy graph density layout). */
export const LAYOUT_NODE_CARD_GAP = 14;

function minCenterDx(): number {
  return LAYOUT_NODE_WIDTH + LAYOUT_NODE_CARD_GAP;
}

function minCenterDy(): number {
  return VIEWPORT_NODE_HEIGHT + LAYOUT_NODE_CARD_GAP;
}

function downwardChildPosition(
  parentPosition: { x: number; y: number },
  childIdx: number,
  rowHeight: number,
): { x: number; y: number } {
  return {
    x: parentPosition.x,
    y: parentPosition.y + (childIdx + 1) * rowHeight,
  };
}

function orderNodesWithVisibleChildren<NData extends Record<string, unknown>>(
  nodes: readonly Node<NData>[],
  containmentPairs: readonly { parent: string; child: string }[] = [],
): Node<NData>[] {
  if (containmentPairs.length === 0) return [...nodes];
  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const childIds = new Set<string>();
  const childrenByParent = new Map<string, Node<NData>[]>();

  for (const pair of containmentPairs) {
    const parent = nodeById.get(pair.parent);
    const child = nodeById.get(pair.child);
    if (!parent || !child || pair.parent === pair.child || childIds.has(pair.child)) continue;
    childIds.add(pair.child);
    const children = childrenByParent.get(pair.parent) ?? [];
    children.push(child);
    childrenByParent.set(pair.parent, children);
  }

  const ordered: Node<NData>[] = [];
  const seen = new Set<string>();
  for (const node of nodes) {
    if (childIds.has(node.id)) continue;
    ordered.push(node);
    seen.add(node.id);
    for (const child of childrenByParent.get(node.id) ?? []) {
      ordered.push(child);
      seen.add(child.id);
    }
  }
  for (const node of nodes) {
    if (!seen.has(node.id)) ordered.push(node);
  }
  return ordered;
}

/**
 * Place every visible node on a single circle with equal angular spacing.
 *
 * The radius is derived from the card's axis-aligned footprint: adjacent
 * center points stay at least the card diagonal apart, which guarantees
 * the rectangles cannot overlap on both axes at the same time.
 */
export function circularLayout<NData extends Record<string, unknown>>(
  nodes: Node<NData>[],
  options: CircularLayoutOptions = {},
): Node<NData>[] {
  if (nodes.length === 0) return nodes;

  const orderedNodes = orderNodesWithVisibleChildren(nodes, options.containmentPairs);
  const ids = orderedNodes.map((node) => node.id);
  const hw = LAYOUT_NODE_WIDTH / 2;
  const hh = VIEWPORT_NODE_HEIGHT / 2;
  const n = nodes.length;
  const minimumChord = Math.hypot(minCenterDx(), minCenterDy()) + 1;
  const radius =
    n <= 1 ? 0 : minimumChord / (2 * Math.sin(Math.PI / n));
  const angleStep = (Math.PI * 2) / n;
  const startAngle = options.startAngle ?? -Math.PI / 2;
  const centers = new Map<string, { x: number; y: number }>();

  orderedNodes.forEach((node, index) => {
    const angle = startAngle + index * angleStep;
    centers.set(node.id, {
      x: Math.cos(angle) * radius,
      y: Math.sin(angle) * radius,
    });
  });

  resolveOverlapsUntilClear(
    centers,
    ids,
    () => 0.5,
    Math.max(2, n),
  );

  let minX = Infinity;
  let minY = Infinity;
  const topLeft = new Map<string, { x: number; y: number }>();
  for (const node of nodes) {
    const center = centers.get(node.id)!;
    const position = {
      x: center.x - hw,
      y: center.y - hh,
    };
    topLeft.set(node.id, position);
    minX = Math.min(minX, position.x);
    minY = Math.min(minY, position.y);
  }

  const dx = Number.isFinite(minX) ? CLUSTER_MARGIN - minX : 0;
  const dy = Number.isFinite(minY) ? CLUSTER_MARGIN - minY : 0;

  return nodes.map((node) => {
    const position = topLeft.get(node.id)!;
    return {
      ...node,
      position: {
        x: position.x + dx,
        y: position.y + dy,
      },
    };
  });
}

function aabbOverlapCenters(
  pa: { x: number; y: number },
  pb: { x: number; y: number },
): boolean {
  return Math.abs(pa.x - pb.x) < minCenterDx() && Math.abs(pa.y - pb.y) < minCenterDy();
}

function separateAxisAlignedNodes(
  pa: { x: number; y: number },
  pb: { x: number; y: number },
  rng: () => number,
): void {
  const minDx = minCenterDx();
  const minDy = minCenterDy();
  const dx = pb.x - pa.x;
  const dy = pb.y - pa.y;
  const overlapX = minDx - Math.abs(dx);
  const overlapY = minDy - Math.abs(dy);
  if (overlapX <= 0 || overlapY <= 0) return;
  if (overlapX < overlapY) {
    const push = overlapX / 2;
    const s = Math.sign(dx) || (rng() < 0.5 ? -1 : 1);
    const step = s * push;
    pa.x -= step;
    pb.x += step;
  } else {
    const push = overlapY / 2;
    const s = Math.sign(dy) || (rng() < 0.5 ? -1 : 1);
    const step = s * push;
    pa.y -= step;
    pb.y += step;
  }
}

/** Repeat pairwise AABB separation until no overlaps remain (or cap). */
function resolveOverlapsUntilClear(
  pos: Map<string, { x: number; y: number }>,
  ids: readonly string[],
  rng: () => number,
  maxPasses: number,
): void {
  for (let pass = 0; pass < maxPasses; pass++) {
    let overlaps = 0;
    for (let i = 0; i < ids.length; i++) {
      for (let j = i + 1; j < ids.length; j++) {
        const pa = pos.get(ids[i]!)!;
        const pb = pos.get(ids[j]!)!;
        if (aabbOverlapCenters(pa, pb)) {
          overlaps += 1;
          separateAxisAlignedNodes(pa, pb, rng);
        }
      }
    }
    if (overlaps === 0) return;
  }
}

export interface ForceDirectedLayoutOptions {
  /** PRNG (default `Math.random`). Tests should pass {@link mulberry32}. */
  rng?: () => number;
  iterations?: number;
  idealEdgeLength?: number;
  /** Early stop when max movement per tick falls below this (graph units). */
  convergenceEpsilon?: number;
  /** Stop after this many ticks with movement under epsilon (default 10). */
  stableTicksToStop?: number;
}

export function relationDegreeByNode(
  nodeIds: readonly string[],
  edges: readonly Pick<Edge, "source" | "target">[],
): Map<string, number> {
  const degrees = new Map(nodeIds.map((id) => [id, 0]));
  for (const edge of edges) {
    const source = String(edge.source);
    const target = String(edge.target);
    if (source === target) continue;
    if (degrees.has(source)) degrees.set(source, degrees.get(source)! + 1);
    if (degrees.has(target)) degrees.set(target, degrees.get(target)! + 1);
  }
  return degrees;
}

export function relationshipSizeTier(degree: number, maxDegree: number): 1 | 2 | 3 | 4 | 5 {
  if (maxDegree <= 0 || degree <= 0) return 1;
  return Math.min(5, Math.max(1, Math.ceil((degree / maxDegree) * 5))) as 1 | 2 | 3 | 4 | 5;
}

export function relationshipScaleForTier(tier: 1 | 2 | 3 | 4 | 5): number {
  return {
    1: 0.84,
    2: 0.88,
    3: 0.92,
    4: 0.96,
    5: 1,
  }[tier];
}

function centralizeByRelationshipDegree(
  pos: Map<string, { x: number; y: number }>,
  ids: readonly string[],
  edges: readonly Pick<Edge, "source" | "target">[],
  rng: () => number,
): void {
  if (ids.length <= 2) return;
  const degree = relationDegreeByNode(ids, edges);
  const maxDegree = Math.max(0, ...Array.from(degree.values()));
  if (maxDegree <= 0) return;
  const center = {
    x: ids.reduce((sum, id) => sum + pos.get(id)!.x, 0) / ids.length,
    y: ids.reduce((sum, id) => sum + pos.get(id)!.y, 0) / ids.length,
  };
  const spacing = Math.max(minCenterDx(), minCenterDy()) * 1.08;
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  const ordered = [...ids].sort((a, b) => {
    const degreeDelta = (degree.get(b) ?? 0) - (degree.get(a) ?? 0);
    if (degreeDelta !== 0) return degreeDelta;
    const pa = pos.get(a)!;
    const pb = pos.get(b)!;
    const da = Math.hypot(pa.x - center.x, pa.y - center.y);
    const db = Math.hypot(pb.x - center.x, pb.y - center.y);
    if (da !== db) return da - db;
    return a.localeCompare(b);
  });

  ordered.forEach((id, ordinal) => {
    const p = pos.get(id)!;
    const forceAngle = Math.atan2(p.y - center.y, p.x - center.x);
    const spiralAngle = ordinal * goldenAngle;
    const angle = Number.isFinite(forceAngle) ? forceAngle * 0.45 + spiralAngle * 0.55 : spiralAngle;
    const radius = spacing * Math.sqrt(ordinal);
    p.x = center.x + Math.cos(angle) * radius + (rng() - 0.5) * 0.01;
    p.y = center.y + Math.sin(angle) * radius + (rng() - 0.5) * 0.01;
  });
  resolveOverlapsUntilClear(pos, ids, rng, 220);
}

/**
 * **Random initial top-left positions** inside a bounded arena, then
 * force-directed relaxation with:
 * - repulsion between all node **centers**
 * - spring attraction on edges toward `idealEdgeLength`
 * - **axis-aligned separation** using {@link LAYOUT_NODE_WIDTH} ×
 *   {@link VIEWPORT_NODE_HEIGHT} + {@link LAYOUT_NODE_CARD_GAP} so cards do not overlap
 * - cooling + optional early exit when nearly stable
 *
 * Output is normalized so the bounding box of top-left corners starts at
 * `(CLUSTER_MARGIN, CLUSTER_MARGIN)`.
 */
export function forceDirectedLayoutFromRandomSeed<NData extends Record<string, unknown>>(
  nodes: Node<NData>[],
  edges: Edge[],
  opts: ForceDirectedLayoutOptions = {},
): Node<NData>[] {
  if (nodes.length === 0) return nodes;

  const rng = opts.rng ?? Math.random;
  const maxIter = opts.iterations ?? 180;
  const idealEdgeLength = opts.idealEdgeLength ?? 96;
  const convergenceEpsilon = opts.convergenceEpsilon ?? 0.035;
  const stableTicksToStop = opts.stableTicksToStop ?? 12;

  const ids = nodes.map((n) => n.id);
  const hw = LAYOUT_NODE_WIDTH / 2;
  const hh = VIEWPORT_NODE_HEIGHT / 2;
  const n = nodes.length;
  const span = Math.max(
    420,
    Math.ceil(Math.sqrt(Math.max(n, 1))) * (LAYOUT_NODE_WIDTH + LAYOUT_NODE_CARD_GAP + 40),
  );

  const pos = new Map<string, { x: number; y: number }>();
  for (const node of nodes) {
    const x =
      CLUSTER_MARGIN +
      rng() * Math.max(LAYOUT_NODE_CARD_GAP, span - LAYOUT_NODE_WIDTH - LAYOUT_NODE_CARD_GAP);
    const y =
      CLUSTER_MARGIN +
      rng() * Math.max(LAYOUT_NODE_CARD_GAP, span - VIEWPORT_NODE_HEIGHT - LAYOUT_NODE_CARD_GAP);
    pos.set(node.id, { x: x + hw, y: y + hh });
  }

  const edgePairs: [string, string][] = [];
  for (const e of edges) {
    const s = String(e.source);
    const t = String(e.target);
    if (s === t || !pos.has(s) || !pos.has(t)) continue;
    edgePairs.push([s, t]);
  }

  const kRep = 5200;
  const kSpring = 0.024;
  const minRepulseDist = Math.hypot(LAYOUT_NODE_WIDTH, VIEWPORT_NODE_HEIGHT) * 0.42;
  const minCx = minCenterDx();
  const minCy = minCenterDy();

  let stableRun = 0;

  for (let iter = 0; iter < maxIter; iter++) {
    const cool = 1 - iter / (maxIter + 1);
    const temp = 3.6 * cool + 0.18;
    let maxMove = 0;

    const disp = new Map<string, { x: number; y: number }>();
    for (const id of ids) disp.set(id, { x: 0, y: 0 });

    for (let i = 0; i < ids.length; i++) {
      for (let j = i + 1; j < ids.length; j++) {
        const a = ids[i]!;
        const b = ids[j]!;
        const pa = pos.get(a)!;
        const pb = pos.get(b)!;
        let dx = pa.x - pb.x;
        let dy = pa.y - pb.y;
        let distSq = dx * dx + dy * dy;
        if (distSq < 1e-8) {
          dx = (rng() - 0.5) * 0.04;
          dy = (rng() - 0.5) * 0.04;
          distSq = dx * dx + dy * dy;
        }
        const dist = Math.sqrt(distSq);
        const effDist = Math.max(dist, minRepulseDist);
        const distSqEff = effDist * effDist;
        const f = kRep / distSqEff;
        const fx = (dx / dist) * f;
        const fy = (dy / dist) * f;
        const da = disp.get(a)!;
        const db = disp.get(b)!;
        da.x += fx;
        da.y += fy;
        db.x -= fx;
        db.y -= fy;

        if (aabbOverlapCenters(pa, pb)) {
          const adx = pa.x - pb.x;
          const ady = pa.y - pb.y;
          let sx = adx;
          let sy = ady;
          if (Math.abs(sx) < 1e-8 && Math.abs(sy) < 1e-8) {
            sx = rng() - 0.5;
            sy = rng() - 0.5;
          }
          const dAB = Math.hypot(sx, sy) + 1e-6;
          const ovx = minCx - Math.abs(pa.x - pb.x);
          const ovy = minCy - Math.abs(pa.y - pb.y);
          const pen = Math.max(0, Math.min(ovx, ovy));
          const burst = 0.55 * (pen + 2);
          const bx = (sx / dAB) * burst;
          const by = (sy / dAB) * burst;
          da.x += bx;
          da.y += by;
          db.x -= bx;
          db.y -= by;
        }
      }
    }

    for (const [a, b] of edgePairs) {
      const pa = pos.get(a)!;
      const pb = pos.get(b)!;
      const dx = pb.x - pa.x;
      const dy = pb.y - pa.y;
      const dist = Math.sqrt(dx * dx + dy * dy) + 1e-6;
      const diff = dist - idealEdgeLength;
      const f = kSpring * diff;
      const fx = (dx / dist) * f;
      const fy = (dy / dist) * f;
      const da = disp.get(a)!;
      const db = disp.get(b)!;
      da.x += fx;
      da.y += fy;
      db.x -= fx;
      db.y -= fy;
    }

    for (const id of ids) {
      const d = disp.get(id)!;
      const mag = Math.hypot(d.x, d.y);
      if (mag < 1e-10) continue;
      const scale = Math.min(mag, temp) / mag;
      const stepX = d.x * scale;
      const stepY = d.y * scale;
      maxMove = Math.max(maxMove, Math.hypot(stepX, stepY));
      const p = pos.get(id)!;
      p.x += stepX;
      p.y += stepY;
    }

    for (let i = 0; i < ids.length; i++) {
      for (let j = i + 1; j < ids.length; j++) {
        separateAxisAlignedNodes(pos.get(ids[i]!)!, pos.get(ids[j]!)!, rng);
      }
    }

    if (maxMove < convergenceEpsilon) {
      stableRun += 1;
      if (stableRun >= stableTicksToStop) break;
    } else {
      stableRun = 0;
    }
  }

  resolveOverlapsUntilClear(pos, ids, rng, 280);
  centralizeByRelationshipDegree(pos, ids, edgePairs.map(([source, target]) => ({ source, target })), rng);

  let minX = Infinity;
  let minY = Infinity;
  const tlScratch = new Map<string, { x: number; y: number }>();
  for (const node of nodes) {
    const c = pos.get(node.id)!;
    const tl = { x: c.x - hw, y: c.y - hh };
    tlScratch.set(node.id, tl);
    minX = Math.min(minX, tl.x);
    minY = Math.min(minY, tl.y);
  }
  const dx = Number.isFinite(minX) ? CLUSTER_MARGIN - minX : 0;
  const dy = Number.isFinite(minY) ? CLUSTER_MARGIN - minY : 0;

  return nodes.map((node) => {
    const tl = tlScratch.get(node.id);
    if (!tl) return node;
    return {
      ...node,
      position: { x: tl.x + dx, y: tl.y + dy },
    };
  });
}

const STORAGE_PREFIX = "bot050:positions:";

export interface PositionMap {
  [nodeId: string]: { x: number; y: number };
}

export function loadPositions(sceneId: string): PositionMap {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(STORAGE_PREFIX + sceneId);
    return raw ? (JSON.parse(raw) as PositionMap) : {};
  } catch {
    return {};
  }
}

export function savePositions(sceneId: string, positions: PositionMap): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(STORAGE_PREFIX + sceneId, JSON.stringify(positions));
  } catch {
    // quota / disabled — silently ignore; layout falls back to dagre next load
  }
}

export function applySavedPositions<NData extends Record<string, unknown>>(
  nodes: Node<NData>[],
  saved: PositionMap,
): Node<NData>[] {
  return nodes.map((n) => (saved[n.id] ? { ...n, position: saved[n.id] } : n));
}

/**
 * Re-key saved positions when a replacement draft is about to be
 * committed.
 *
 * When the agent updates a committed entity, the change lands as a
 * copy-on-write replacement: a NEW draft row with a fresh random id
 * (`draftId`) plus `draft_replaces_id` pointing back at the original
 * (`originalId`). The user may drag this draft on the canvas, which
 * saves the position under `draftId`. On commit the draft's fields
 * are folded onto the original and the draft row is deleted —
 * leaving a now-orphaned position entry under `draftId` while the
 * original (which the canvas now renders) gets re-laid by dagre.
 *
 * Migrating the position from `draftId` to `originalId` BEFORE the
 * commit means the post-commit canvas reload picks up the user's
 * manual placement instead of snapping back to the auto layout.
 *
 * Conflict policy: if both keys already exist, the draft's position
 * wins (it represents the user's most recent intent — the original's
 * old position becomes stale once the user committed an edit).
 */
export function migrateReplacementPositions(
  sceneId: string,
  draftToOriginal: Map<string, string>,
): void {
  if (draftToOriginal.size === 0) return;
  const positions = loadPositions(sceneId);
  let touched = false;
  for (const [draftId, originalId] of draftToOriginal) {
    const draftPos = positions[draftId];
    if (!draftPos) continue;
    positions[originalId] = draftPos;
    delete positions[draftId];
    touched = true;
  }
  if (touched) savePositions(sceneId, positions);
}
