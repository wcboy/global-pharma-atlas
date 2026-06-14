import type { Edge, Node } from "@xyflow/react";
import type Graph from "graphology";
import type { ContainmentEdge as ContainmentEdgeData, Entity, Group, Relation } from "../store";
import { SIGMA_HTML_CARD_HEIGHT, SIGMA_HTML_CARD_WIDTH } from "./canvasConstants";
import { LAYOUT_NODE_WIDTH, VIEWPORT_NODE_HEIGHT } from "./layout";
import { topLeftFromNodeGraphCenter } from "./nodeGraphGeometry";
import type { GroupOverlayBounds, PolicyEdgeData, PolicyNodeData } from "./types";

/**
 * Tight dashed frame around members (Sigma + RF). Slightly generous so the
 * stroke and top label do not clip the node card / icon.
 */
const GROUP_PADDING = 12;

/** Policy node on-canvas hull (matches Sigma HTML card centered on RF anchor). */
function memberVisualHullFromRfTopLeft(tl: { x: number; y: number }): {
  left: number;
  top: number;
  right: number;
  bottom: number;
} {
  const cx = tl.x + LAYOUT_NODE_WIDTH / 2;
  const cy = tl.y + VIEWPORT_NODE_HEIGHT / 2;
  const hw = SIGMA_HTML_CARD_WIDTH / 2;
  const hh = SIGMA_HTML_CARD_HEIGHT / 2;
  return { left: cx - hw, top: cy - hh, right: cx + hw, bottom: cy + hh };
}

function entityTopLeftFromSeedOrGraph(
  nodeId: string,
  fallbackTopLeft: { x: number; y: number },
  graph?: Graph,
): { x: number; y: number } {
  if (graph?.hasNode(nodeId)) {
    return topLeftFromNodeGraphCenter({
      x: graph.getNodeAttribute(nodeId, "x") as number,
      y: graph.getNodeAttribute(nodeId, "y") as number,
    });
  }
  return fallbackTopLeft;
}

export function buildFlowNodes(
  entities: Entity[],
  draftIds: ReadonlySet<string> = new Set(),
): Node<PolicyNodeData>[] {
  return entities.map((entity) => ({
    id: entity.id,
    type: "policy",
    position: { x: 0, y: 0 },
    width: LAYOUT_NODE_WIDTH,
    height: VIEWPORT_NODE_HEIGHT,
    data: {
      entity,
      narrativeCount:
        "narrative_count" in entity && typeof entity.narrative_count === "number"
          ? entity.narrative_count
          : undefined,
      isDraft: draftIds.has(entity.id),
    },
  }));
}

export function buildFlowEdges(
  relations: Relation[],
  visibleEntityIds: Set<string>,
  draftIds: ReadonlySet<string> = new Set(),
): Edge<PolicyEdgeData>[] {
  return relations
    .filter((relation) => visibleEntityIds.has(relation.src_id) && visibleEntityIds.has(relation.dst_id))
    .map((relation) => ({
      id: relation.id,
      source: relation.src_id,
      target: relation.dst_id,
      type: "policy",
      data: { relation, isDraft: draftIds.has(relation.id) },
    }));
}

/**
 * Slice K — visual nesting links from an expanded parent to each of its
 * still-visible children. Rendered with a dedicated edge type so the
 * canvas can dash + de-emphasize them; they carry no relation payload
 * because they're a UI affordance, not a domain edge.
 */
export function buildContainmentEdges(
  containmentEdges: readonly ContainmentEdgeData[],
): Edge[] {
  return containmentEdges.map(({ parent, child }) => ({
    id: `contain__${parent}__${child}`,
    source: parent,
    target: child,
    type: "containment",
    selectable: false,
    focusable: false,
  }));
}

export function buildGroupOverlayBounds(
  groups: Group[],
  nodes: Node<PolicyNodeData>[],
  draftIds: ReadonlySet<string> = new Set(),
  graph?: Graph,
): GroupOverlayBounds[] {
  const nodeById = new Map(nodes.map((node) => [node.id, node]));

  const raw = groups.flatMap((group) => {
    const members = group.member_node_ids
      .map((memberId) => nodeById.get(memberId))
      .filter((node): node is Node<PolicyNodeData> => Boolean(node));

    if (members.length === 0) return [];

    const hulls = members.map((node) =>
      memberVisualHullFromRfTopLeft(entityTopLeftFromSeedOrGraph(node.id, node.position, graph)),
    );
    const left = Math.min(...hulls.map((h) => h.left));
    const top = Math.min(...hulls.map((h) => h.top));
    const right = Math.max(...hulls.map((h) => h.right));
    const bottom = Math.max(...hulls.map((h) => h.bottom));

    return [
      {
        group,
        x: left - GROUP_PADDING,
        y: top - GROUP_PADDING,
        width: right - left + GROUP_PADDING * 2,
        height: bottom - top + GROUP_PADDING * 2,
        isDraft: draftIds.has(group.id),
        memberCount: members.length,
      },
    ];
  });

  raw.sort((a, b) => b.memberCount - a.memberCount);
  return raw;
}
