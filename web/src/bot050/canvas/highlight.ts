import type { Group, Issue, Relation } from "../store";
import type { Selection } from "../store/types";

/**
 * Selection-aware highlight sets for the policy canvas (Slice I).
 *
 * Spec — by selection.type:
 *   null      → all edges dimmed, no nodes dimmed
 *   "entity"  → highlight self + first-level neighbors + edges connecting them
 *   "relation"→ highlight both endpoints + the edge itself
 *   "group"   → highlight all member nodes + edges where BOTH endpoints are members
 *   "issue"   → highlight anchored nodes, anchored relations, and relations inside anchored nodes
 *
 * `null` for either set means "no dimming for this kind". An empty Set
 * means "dim every one of this kind". The PolicyGraphCanvas turns this
 * into per-node / per-edge `data.isDimmed` booleans.
 */
export interface HighlightSets {
  nodes: Set<string> | null;
  edges: Set<string> | null;
}

export function computeHighlightSets(
  selection: Selection,
  relations: readonly Relation[],
  groups: readonly Group[],
  issues?: ReadonlyMap<string, Issue>,
): HighlightSets {
  if (selection.type === "issue") {
    if (!selection.id) return { nodes: null, edges: null };
    const issue = issues?.get(selection.id);
    if (!issue) return { nodes: null, edges: null };

    const anchoredNodes = new Set<string>(issue.anchored_entity_ids);
    const edges = new Set<string>(issue.anchored_relation_ids);
    for (const r of relations) {
      if (anchoredNodes.has(r.src_id) && anchoredNodes.has(r.dst_id)) {
        edges.add(r.id);
      }
    }
    const nodes = new Set<string>(anchoredNodes);
    for (const r of relations) {
      if (!edges.has(r.id)) continue;
      nodes.add(r.src_id);
      nodes.add(r.dst_id);
    }
    if (nodes.size === 0 && edges.size === 0) return { nodes: null, edges: null };
    return { nodes, edges };
  }

  if (selection.type === null || selection.id === null) {
    return { nodes: null, edges: new Set<string>() };
  }

  if (selection.type === "entity") {
    const id = selection.id;
    const nodes = new Set<string>([id]);
    const edges = new Set<string>();
    for (const r of relations) {
      if (r.src_id === id) {
        nodes.add(r.dst_id);
        edges.add(r.id);
      } else if (r.dst_id === id) {
        nodes.add(r.src_id);
        edges.add(r.id);
      }
    }
    return { nodes, edges };
  }

  if (selection.type === "relation") {
    const r = relations.find((x) => x.id === selection.id);
    if (!r) return { nodes: null, edges: new Set<string>() };
    return {
      nodes: new Set<string>([r.src_id, r.dst_id]),
      edges: new Set<string>([r.id]),
    };
  }

  if (selection.type === "group") {
    const g = groups.find((x) => x.id === selection.id);
    if (!g) return { nodes: null, edges: new Set<string>() };
    const members = new Set<string>(g.member_node_ids);
    const internalEdges = new Set<string>();
    for (const r of relations) {
      if (members.has(r.src_id) && members.has(r.dst_id)) {
        internalEdges.add(r.id);
      }
    }
    return { nodes: members, edges: internalEdges };
  }

  return { nodes: null, edges: null };
}
