import type {
  AgentDraftEvent,
  DraftSolutionPayload,
} from "../chat/types";
import type { components } from "../types/api";

type Schema<K extends keyof components["schemas"]> = components["schemas"][K];

export type Scene = Schema<"SceneRead">;
export type SceneListItem = Schema<"SceneWithCounts">;
export type Entity = Schema<"EntityRead">;
export type Relation = Schema<"RelationRead">;
export type Group = Schema<"GroupRead">;
export type Narrative = Schema<"NarrativeRead">;
// `documents` field still loaded by loadSceneGraph so PropertyEditor +
// IssuesPanel can resolve historical source_ref → filename. The legacy
// ingestion entry points were retired in Phase C Slice E.
export type DocumentMeta = Schema<"DocumentRead">;
export type Issue = Schema<"IssueRead">;
export type Severity = Schema<"Severity">;
export type IssueStatus = Schema<"IssueStatus">;
// Cite-2: chat-uploaded files referenced by Citation.doc_id. Loaded
// alongside documents so the citation viewer can resolve doc_id →
// {filename, mime_type} without an extra round-trip.
export type Attachment = Schema<"AttachmentRead">;
export type Citation = Schema<"Citation">;

export type SelectionType = "entity" | "relation" | "group" | "issue" | null;

export interface Selection {
  type: SelectionType;
  id: string | null;
}

export interface PolicyGraphState {
  scenes: SceneListItem[];
  activeSceneId: string | null;
  /** Scene id currently being fetched by `loadSceneGraph`, if any. */
  loadingSceneId: string | null;
  entities: Map<string, Entity>;
  relations: Map<string, Relation>;
  groups: Map<string, Group>;
  documents: DocumentMeta[];
  /** Cite-2: chat attachments for the active scene, keyed by attachment id.
   * Populated by loadSceneGraph; the citation viewer reads
   * `attachments.get(citation.doc_id)` to learn filename + mime type. */
  attachments: Map<string, Attachment>;
  selectedNarratives: Narrative[];
  selectedEntityIdsForGroup: Set<string>;
  selection: Selection;
  /** Issue ID currently shown in the read-only preview drawer. Distinct
   * from `selection` so opening the preview does not steal the canvas
   * highlight when the user is exploring problems while keeping a node
   * selected. Cleared by clicking close, hitting ESC, or scene change. */
  previewIssueId: string | null;
  /** Entity IDs created via Add-entity in this session.
   * They are visible in the canvas even when no relation references
   * them yet, so the user sees their click landed.
   * Cleared on scene change or full reload. */
  recentlyCreatedEntityIds: Set<string>;
  /** Issues belonging to the active scene, keyed by issue id. */
  issues: Map<string, Issue>;

  /**
   * Agent draft sandbox state — applied to the canvas as
   * dashed/translucent overlays until the user commits or discards via
   * the chat panel's status bar.
   *
   * `draftEntityIds` etc. — ids of draft rows (pure-add OR replacement)
   *   inserted into the corresponding Map. The PolicyNode/PolicyEdge
   *   components read membership from these sets to decide visual state.
   * `tombstonedEntityIds` etc. — committed-row ids the agent has marked
   *   for deletion. They stay in the Map so the user can still hover to
   *   read them, but are filtered out by the visible-* selectors.
   * `replacedEntityIds` etc. — committed-row ids the agent has overlaid
   *   with a replacement draft. Filtered out so we render the draft
   *   instead of the original.
   */
  agentDraftSessionId: string | null;
  draftEntityIds: Set<string>;
  draftRelationIds: Set<string>;
  draftGroupIds: Set<string>;
  /** Issue + solution drafts are tracked even though they don't render
   * on the canvas — the chat panel's sandbox bar counts them so the
   * user can see / commit / discard agent-authored issues + solutions. */
  draftIssueIds: Set<string>;
  draftSolutionIds: Set<string>;
  /** SSE draft_solution_* payloads — merged into issue UI before commit. */
  draftSolutionById: Map<string, DraftSolutionPayload>;
  tombstonedEntityIds: Set<string>;
  tombstonedRelationIds: Set<string>;
  tombstonedGroupIds: Set<string>;
  tombstonedIssueIds: Set<string>;
  tombstonedSolutionIds: Set<string>;
  replacedEntityIds: Set<string>;
  replacedRelationIds: Set<string>;
  replacedGroupIds: Set<string>;
  replacedIssueIds: Set<string>;
  replacedSolutionIds: Set<string>;

  /** Slice I — incremented when the user clicks "auto-layout". The
   * canvas's layout effect depends on this so a bump forces a fresh
   * selected auto-layout pass. The action drops saved positions for the
   * active scene first so the auto layout actually wins. */
  layoutNonce: number;

  /**
   * Which auto-layout algorithm to apply after saved positions are cleared
   * (`cluster` = actor_type columns; `network_density` = degree-centric rings;
   * `circle` = evenly spaced non-overlapping circle).
   */
  layoutStrategy: "cluster" | "network_density" | "circle";

  /** UX-1 — incremented after every successful mutation that should
   * surface in the right-sidebar audit feed (manual create/update/delete,
   * agent commit, agent discard). RevisionsTimeline subscribes to this
   * and re-fetches; bumping is the only signal that drives auto-refresh
   * besides scene change. */
  revisionsTick: number;

  /** Slice K — parent entity IDs the user has explicitly expanded. By
   * default every parent is collapsed: its children (entities listed in
   * `parent.sub_entity_ids`) are HIDDEN from the canvas and any relation
   * touching a child is REROUTED to the parent so the inheritance shows
   * naturally. Toggling a parent into this set un-hides its children and
   * draws a dashed containment edge parent→child. Reset on scene change. */
  expandedParentIds: Set<string>;

  /**
   * Two-click relation creation (toolbar「连线」): source entity id while
   * waiting for a target node click. Cleared on scene change, pane click,
   * Esc, or after a successful `createRelation`. React Flow can still use
   * drag handles; this complements Sigma where handles are absent.
   */
  relationLinkSourceEntityId: string | null;

  // Actions
  loadScenes: () => Promise<void>;
  createSceneAndActivate: (input: Schema<"SceneCreate">) => Promise<void>;
  loadSceneGraph: (sceneId: string) => Promise<void>;
  deleteScene: (sceneId: string) => Promise<void>;
  /** Slice M.6 — rename a scene in place. Optimistic: updates the
   * local list immediately, rolls back on API failure. */
  renameScene: (sceneId: string, name: string) => Promise<void>;
  loadIssuesForScene: (sceneId: string) => Promise<void>;
  createIssue: (input: Schema<"IssueCreate">) => Promise<Issue>;
  updateIssue: (id: string, patch: Schema<"IssueUpdate">) => Promise<Issue>;
  deleteIssue: (id: string) => Promise<void>;
  loadNarrativesForSelection: () => Promise<void>;
  setActiveScene: (sceneId: string | null) => void;
  setSelection: (selection: Selection) => void;
  /** Open or close the issue preview drawer. Pass `null` to dismiss. */
  setPreviewIssueId: (issueId: string | null) => void;
  toggleEntityForGroupSelection: (entityId: string) => void;
  /** Drop saved drag positions for the active scene + bump layoutNonce
   * so the canvas re-runs layout from scratch. */
  requestRelayout: (strategy?: "cluster" | "network_density" | "circle") => void;
  /** Bump revisionsTick — the right-sidebar audit feed re-fetches when
   * this value changes. Called from every mutation success path. */
  bumpRevisions: () => void;
  /** Slice K — flip a parent entity between collapsed and expanded.
   * Wired to the canvas's expand/collapse caret on the parent node. */
  toggleParentExpanded: (entityId: string) => void;

  /** Start two-click link when selection is an entity (see `relationLinkSourceEntityId`). */
  beginRelationLinkFromSelection: () => void;
  clearRelationLinkSource: () => void;
  /** Completes link source → target; clears pending; selects new relation. */
  completeRelationLinkToEntity: (targetEntityId: string) => Promise<Relation | null>;

  createEntity: (input: Schema<"EntityCreate">) => Promise<Entity>;
  updateEntity: (id: string, patch: Schema<"EntityUpdate">) => Promise<Entity>;
  deleteEntity: (id: string) => Promise<void>;

  createRelation: (input: Schema<"RelationCreate">) => Promise<Relation>;
  updateRelation: (id: string, patch: Schema<"RelationUpdate">) => Promise<Relation>;
  deleteRelation: (id: string) => Promise<void>;

  createGroup: (input: Schema<"GroupCreate">) => Promise<Group>;
  updateGroup: (id: string, patch: Schema<"GroupUpdate">) => Promise<Group>;
  deleteGroup: (id: string) => Promise<void>;

  /**
   * Agent-draft actions.
   *
   * `setAgentDraftSession`: called by ChatPanel when its session
   *   becomes active. Resets all draft state. Pass null to detach.
   * `applyAgentDraftEvent`: dispatch a single SSE draft_* event to
   *   update the per-row draft state. Idempotent on repeated events.
   * `clearAgentDrafts`: wipe local draft state without touching the
   *   server (used after commit/discard, both of which the chat panel
   *   triggers explicitly via its sandbox bar).
   */
  setAgentDraftSession: (sessionId: string | null) => void;
  applyAgentDraftEvent: (event: AgentDraftEvent) => void;
  clearAgentDrafts: () => void;
}
