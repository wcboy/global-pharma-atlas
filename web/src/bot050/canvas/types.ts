import type { Entity, Group, Relation } from "../store";
import type { IssueAnchor } from "./issueVisuals";

export interface PolicyNodeData extends Record<string, unknown> {
  entity: Entity;
  narrativeCount?: number;
  /** Number of visible policy relations touching this node. */
  relationshipDegree?: number;
  /** Five visual size buckets derived from relationshipDegree, 1 = smallest, 5 = largest. */
  relationshipSizeTier?: 1 | 2 | 3 | 4 | 5;
  /** Visual scale for the node card / Sigma hit target. Higher degree means larger. */
  relationshipScale?: number;
  /** Number of child entities available in the current rendered scene.
   * This can differ from entity.sub_entity_ids when postprocess parents
   * aggregate children across multiple scenes. */
  visibleSubEntityCount?: number;
  issueAnchors?: IssueAnchor[];
  /** Marks this node as an in-flight agent draft so the renderer dashes
   * the border, lowers opacity, and shows the ✨ corner badge. */
  isDraft?: boolean;
  /** Slice I — true when the current selection should de-emphasise this
   * node (it's neither selected nor a first-level neighbor of the
   * selected node / endpoint of the selected relation / member of the
   * selected group). PolicyNode reduces opacity. */
  isDimmed?: boolean;
  /** Slice M.4 — true on a child entity for ~1.2s after its parent
   * expands. PolicyNode renders a violet emphasis ring so the user's
   * eye lands on the just-revealed children. */
  recentlyExpanded?: boolean;
  /** When true, `sub_entity_ids` are shown on canvas (parent expanded).
   * Supplied by PolicyGraphCanvas so nodes avoid per-node Zustand
   * subscriptions — important for large scenes. */
  childrenExpanded?: boolean;
}

export interface PolicyEdgeData extends Record<string, unknown> {
  relation: Relation;
  issueAnchors?: IssueAnchor[];
  /** Same draft flag as PolicyNodeData — dashes the edge stroke. */
  isDraft?: boolean;
  /** Slice I — true when this edge is outside the current selection's
   * highlight set. Default state (no selection) sets this on every
   * edge. PolicyEdge reduces stroke + label opacity. */
  isDimmed?: boolean;
}

export interface GroupOverlayBounds {
  group: Group;
  x: number;
  y: number;
  width: number;
  height: number;
  isDraft?: boolean;
  /** Member count for Sigma z-ordering (larger = outer frame, drawn beneath). */
  memberCount: number;
}
