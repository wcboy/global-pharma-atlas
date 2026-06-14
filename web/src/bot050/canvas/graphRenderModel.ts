import type { DisplayGraph } from "../store/selectors";
import type { Group, Issue, Selection } from "../store/types";
import type { IssueAnchor } from "./issueVisuals";
import type { LayoutStrategy } from "./layout";

/** Values accepted by {@link normalizeCanvasEngine} / {@link getCanvasEngine}. */
export type CanvasEngineId = "xyflow" | "sigma";

/** Maps entity / relation ids to issue anchor badges for canvas decoration. */
export interface GraphIssueAnchorMaps {
  readonly byEntity: ReadonlyMap<string, readonly IssueAnchor[]>;
  readonly byRelation: ReadonlyMap<string, readonly IssueAnchor[]>;
}

/**
 * Store-derived snapshot shared by React Flow today and future WebGL views.
 * Layout positions stay in the view layer (React Flow state / Sigma graph).
 */
export interface PolicyGraphRenderModel {
  activeSceneId: string | null;
  displayGraph: DisplayGraph;
  groups: Group[];
  selection: Selection;
  draftEntityIds: ReadonlySet<string>;
  draftRelationIds: ReadonlySet<string>;
  draftGroupIds: ReadonlySet<string>;
  layoutNonce: number;
  /** Toolbar auto-layout mode: type columns, degree-centric rings, or uniform circle. */
  layoutStrategy: LayoutStrategy;
  expandedParentIds: ReadonlySet<string>;
  issues: ReadonlyMap<string, Issue>;
  anchorMaps: GraphIssueAnchorMaps;
  /** Issue selection drives highlight of anchored entities / relations. */
  issueSelectionAnchorIds: {
    entities: ReadonlySet<string>;
    relations: ReadonlySet<string>;
  };
}

/**
 * Canonical canvas intents (engines call into Zustand via the wired handlers).
 * Phase 1 defines the contract; Sigma wiring lands in Phase 2+.
 */
export interface GraphCanvasCallbacks {
  onSelectEntity: (
    id: string,
    modifiers?: { shiftKey?: boolean; metaKey?: boolean; ctrlKey?: boolean },
  ) => void;
  onSelectRelation: (id: string) => void;
  onSelectGroup: (id: string) => void;
  onPaneClick: () => void;
  onNodeDragCommit: (
    sceneId: string,
    positions: Record<string, { x: number; y: number }>,
  ) => void;
  onConnectNodes: (source: string, target: string) => void | Promise<void>;
}
