/**
 * BOT050 frontend public API (merged into BOT003/web 2026-05-02).
 *
 * Consumers within BOT003/web import:
 *
 *   import { PolicyGraphPanel } from "./bot050";
 *   import "./bot050/styles.css";
 *
 * Pre-merge this was the @bot050/ui npm package boundary; now lives
 * as a regular subdirectory. Advanced consumers can also import the
 * API client + store factory to build alternative shells.
 */
export { PolicyGraphPanel } from "./PolicyGraphPanel";
export type { PolicyGraphPanelProps } from "./PolicyGraphPanel";

export { ApiClient, ApiError, parseErrorResponse } from "./api";
export type {
  ApiClientOptions,
  ApiErrorPayload,
  ListEntitiesParams,
  ListRelationsParams,
} from "./api";

export {
  createPolicyGraphStore,
  selectVisibleEntities,
  selectVisibleGroups,
  selectVisibleRelations,
} from "./store";
export type {
  Entity,
  Group,
  PolicyGraphState,
  PolicyGraphStore,
  Relation,
  Scene,
  SceneListItem,
  Selection,
  SelectionType,
} from "./store";
