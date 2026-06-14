import { nodeGraphCenterFromTopLeft } from "./nodeGraphGeometry";
import type { PolicyNodeData } from "./types";
import { nodeVisualFor, themeTintFor } from "./visuals";

const TAU = Math.PI * 2;
const MIN_SECTOR_SPAN = Math.PI / 90;

export interface ParentSectorNode {
  id: string;
  position: { x: number; y: number };
  data: Pick<PolicyNodeData, "entity">;
}

export interface ParentSectorSpec {
  parentId: string;
  center: { x: number; y: number };
  radius: number;
  startAngle: number;
  endAngle: number;
  fill: string;
}

export function parentSectorCenterFromNodes(
  nodes: readonly Pick<ParentSectorNode, "position">[],
): { x: number; y: number } | null {
  if (nodes.length === 0) return null;
  const centers = nodes.map((node) => nodeGraphCenterFromTopLeft(node.position));
  return {
    x: centers.reduce((sum, point) => sum + point.x, 0) / centers.length,
    y: centers.reduce((sum, point) => sum + point.y, 0) / centers.length,
  };
}

function normalizeAngle(angle: number): number {
  return ((angle % TAU) + TAU) % TAU;
}

function clockwiseDelta(fromAngle: number, toAngle: number): number {
  return normalizeAngle(toAngle - fromAngle);
}

function angleFrom(center: { x: number; y: number }, point: { x: number; y: number }): number {
  return normalizeAngle(Math.atan2(point.y - center.y, point.x - center.x));
}

function distanceFrom(center: { x: number; y: number }, point: { x: number; y: number }): number {
  return Math.hypot(point.x - center.x, point.y - center.y);
}

export function buildParentSectorSpecs(
  nodes: readonly ParentSectorNode[],
  containmentPairs: readonly { parent: string; child: string }[],
  center: { x: number; y: number } | null,
): ParentSectorSpec[] {
  if (!center || containmentPairs.length === 0 || nodes.length === 0) return [];

  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const childIdsByParent = new Map<string, string[]>();
  for (const pair of containmentPairs) {
    if (!nodeById.has(pair.parent) || !nodeById.has(pair.child)) continue;
    const current = childIdsByParent.get(pair.parent) ?? [];
    current.push(pair.child);
    childIdsByParent.set(pair.parent, current);
  }

  const specs: ParentSectorSpec[] = [];
  for (const [parentId, childIds] of childIdsByParent) {
    const parent = nodeById.get(parentId);
    if (!parent || childIds.length === 0) continue;

    const parentCenter = nodeGraphCenterFromTopLeft(parent.position);
    const childCenters = childIds
      .map((childId) => nodeById.get(childId))
      .filter((node): node is ParentSectorNode => Boolean(node))
      .map((node) => nodeGraphCenterFromTopLeft(node.position));
    if (childCenters.length === 0) continue;

    const startAngle = angleFrom(center, parentCenter);
    const maxClockwiseDelta = Math.max(
      ...childCenters.map((childCenter) => clockwiseDelta(startAngle, angleFrom(center, childCenter))),
    );
    const radius = Math.max(
      distanceFrom(center, parentCenter),
      ...childCenters.map((childCenter) => distanceFrom(center, childCenter)),
    );
    const visual = nodeVisualFor(parent.data.entity.node_kind, parent.data.entity.actor_type);

    specs.push({
      parentId,
      center,
      radius,
      startAngle,
      endAngle: startAngle + Math.max(maxClockwiseDelta, MIN_SECTOR_SPAN),
      fill: themeTintFor(visual.color, 0.16),
    });
  }

  return specs;
}

export function sectorPathFromProjector(
  spec: Pick<ParentSectorSpec, "center" | "radius" | "startAngle" | "endAngle">,
  project: (point: { x: number; y: number }) => { x: number; y: number },
): string {
  const center = project(spec.center);
  const span = Math.max(spec.endAngle - spec.startAngle, MIN_SECTOR_SPAN);
  const segmentCount = Math.max(2, Math.ceil(span / (Math.PI / 24)));
  const points: { x: number; y: number }[] = [];

  for (let i = 0; i <= segmentCount; i += 1) {
    const angle = spec.startAngle + (span * i) / segmentCount;
    points.push(
      project({
        x: spec.center.x + Math.cos(angle) * spec.radius,
        y: spec.center.y + Math.sin(angle) * spec.radius,
      }),
    );
  }

  const arc = points.map((point) => `${Math.round(point.x * 1000) / 1000} ${Math.round(point.y * 1000) / 1000}`).join(" L ");
  return `M ${Math.round(center.x * 1000) / 1000} ${Math.round(center.y * 1000) / 1000} L ${arc} Z`;
}
