import { createStore, type StoreApi } from "zustand/vanilla";
import type { ApiClient } from "../api";
import { ApiError } from "../api/errors";
import { listAttachments } from "../chat/api";
import type { AgentDraftEvent, DraftSolutionPayload } from "../chat/types";
import type {
  Attachment,
  Entity,
  Group,
  Issue,
  PolicyGraphState,
  Relation,
  Scene,
  SceneListItem,
  Selection,
  SelectionType,
} from "./types";

/** Prevents duplicate in-flight DELETEs for the same scene (StrictMode / double-clicks). */
const sceneDeleteInFlight = new Set<string>();

/** Only the latest `loadSceneGraph` call may commit graph Maps (rapid scene clicks). */
let sceneLoadGeneration = 0;

function emptyAgentDraftState(): Pick<
  PolicyGraphState,
  | "agentDraftSessionId"
  | "draftEntityIds"
  | "draftRelationIds"
  | "draftGroupIds"
  | "draftIssueIds"
  | "draftSolutionIds"
  | "draftSolutionById"
  | "tombstonedEntityIds"
  | "tombstonedRelationIds"
  | "tombstonedGroupIds"
  | "tombstonedIssueIds"
  | "tombstonedSolutionIds"
  | "replacedEntityIds"
  | "replacedRelationIds"
  | "replacedGroupIds"
  | "replacedIssueIds"
  | "replacedSolutionIds"
> {
  return {
    agentDraftSessionId: null,
    draftEntityIds: new Set(),
    draftRelationIds: new Set(),
    draftGroupIds: new Set(),
    draftIssueIds: new Set(),
    draftSolutionIds: new Set(),
    draftSolutionById: new Map<string, DraftSolutionPayload>(),
    tombstonedEntityIds: new Set(),
    tombstonedRelationIds: new Set(),
    tombstonedGroupIds: new Set(),
    tombstonedIssueIds: new Set(),
    tombstonedSolutionIds: new Set(),
    replacedEntityIds: new Set(),
    replacedRelationIds: new Set(),
    replacedGroupIds: new Set(),
    replacedIssueIds: new Set(),
    replacedSolutionIds: new Set(),
  };
}

/** Drop heavy graph state immediately so Sigma does not keep rendering a stale scene while fetching. */
function sceneSwitchPendingPatch(sceneId: string): Partial<PolicyGraphState> {
  return {
    activeSceneId: sceneId,
    loadingSceneId: sceneId,
    entities: new Map(),
    relations: new Map(),
    groups: new Map(),
    issues: new Map(),
    documents: [],
    attachments: new Map(),
    selectedNarratives: [],
    selectedEntityIdsForGroup: new Set(),
    selection: { type: null, id: null },
    previewIssueId: null,
    recentlyCreatedEntityIds: new Set(),
    expandedParentIds: new Set(),
    relationLinkSourceEntityId: null,
    layoutStrategy: "cluster",
    ...emptyAgentDraftState(),
  };
}

export type PolicyGraphStore = StoreApi<PolicyGraphState>;

function clearMatchingSelection(selection: Selection, type: Exclude<SelectionType, null>, id: string) {
  if (selection.type === type && selection.id === id) {
    return { type: null, id: null };
  }
  return selection;
}

function sceneWithZeroCounts(scene: Scene): SceneListItem {
  return {
    ...scene,
    entity_count: 0,
    relation_count: 0,
  };
}

/**
 * Factory: parameterize by ApiClient so each PolicyGraphPanel instance
 * (and each test) gets its own store. The store closes over `api`.
 *
 * Lives in `zustand/vanilla` (framework-agnostic) so it can be created
 * outside React in tests; React consumers go through StoreProvider
 * (see ../context/StoreContext.tsx, T11) and subscribe via `useStore`.
 */
export function createPolicyGraphStore(api: ApiClient): PolicyGraphStore {
  return createStore<PolicyGraphState>()((set, get) => ({
    scenes: [],
    activeSceneId: null,
    loadingSceneId: null,
    entities: new Map(),
    relations: new Map(),
    groups: new Map(),
    documents: [],
    attachments: new Map(),
    selectedNarratives: [],
    selectedEntityIdsForGroup: new Set(),
    selection: { type: null, id: null },
    previewIssueId: null,
    recentlyCreatedEntityIds: new Set(),
    issues: new Map(),

    agentDraftSessionId: null,
    draftEntityIds: new Set(),
    draftRelationIds: new Set(),
    draftGroupIds: new Set(),
    draftIssueIds: new Set(),
    draftSolutionIds: new Set(),
    draftSolutionById: new Map<string, DraftSolutionPayload>(),
    tombstonedEntityIds: new Set(),
    tombstonedRelationIds: new Set(),
    tombstonedGroupIds: new Set(),
    tombstonedIssueIds: new Set(),
    tombstonedSolutionIds: new Set(),
    replacedEntityIds: new Set(),
    replacedRelationIds: new Set(),
    replacedGroupIds: new Set(),
    replacedIssueIds: new Set(),
    replacedSolutionIds: new Set(),

    layoutNonce: 0,
    layoutStrategy: "cluster",
    revisionsTick: 0,
    expandedParentIds: new Set(),
    relationLinkSourceEntityId: null,

    setActiveScene(sceneId) {
      sceneLoadGeneration += 1;
      set({
        activeSceneId: sceneId,
        loadingSceneId: null,
        relationLinkSourceEntityId: null,
        layoutStrategy: "cluster",
      });
    },

    bumpRevisions() {
      set((state) => ({ revisionsTick: state.revisionsTick + 1 }));
    },

    toggleParentExpanded(entityId) {
      set((state) => {
        const next = new Set(state.expandedParentIds);
        if (next.has(entityId)) next.delete(entityId);
        else next.add(entityId);
        return { expandedParentIds: next };
      });
    },

    beginRelationLinkFromSelection() {
      const s = get().selection;
      if (s.type !== "entity" || !s.id) return;
      set({ relationLinkSourceEntityId: s.id });
    },

    clearRelationLinkSource() {
      set({ relationLinkSourceEntityId: null });
    },

    async completeRelationLinkToEntity(targetEntityId) {
      const source = get().relationLinkSourceEntityId;
      const activeSceneId = get().activeSceneId;
      if (!source || !activeSceneId) {
        set({ relationLinkSourceEntityId: null });
        return null;
      }
      if (source === targetEntityId) {
        set({ relationLinkSourceEntityId: null });
        return null;
      }
      set({ relationLinkSourceEntityId: null });
      try {
        const real = await get().createRelation({
          src_id: source,
          dst_id: targetEntityId,
          label: "新关系",
          interaction_type: "other",
          direction: "directed",
          scene_ids: [activeSceneId],
          created_via: "manual",
        });
        get().setSelection({ type: "relation", id: real.id });
        return real;
      } catch (err) {
        console.error("completeRelationLinkToEntity failed", err);
        return null;
      }
    },

    setSelection(selection) {
      set({ selection });
    },

    setPreviewIssueId(issueId) {
      set({ previewIssueId: issueId });
    },

    requestRelayout(strategy = "cluster") {
      const sceneId = get().activeSceneId;
      if (sceneId && typeof window !== "undefined") {
        try {
          window.localStorage.removeItem(`bot050:positions:${sceneId}`);
        } catch {
          // localStorage disabled — ignore; the nonce bump alone still
          // re-renders against fresh layout because there'd be
          // nothing to merge in.
        }
      }
      set((state) => ({
        layoutNonce: state.layoutNonce + 1,
        layoutStrategy: strategy,
      }));
    },

    toggleEntityForGroupSelection(entityId) {
      const next = new Set(get().selectedEntityIdsForGroup);
      if (next.has(entityId)) {
        next.delete(entityId);
      } else {
        next.add(entityId);
      }
      set({ selectedEntityIdsForGroup: next });
    },

    async loadScenes() {
      const scenes = await api.listScenes();
      const aliveIds = new Set(scenes.map((s) => s.id));
      const cur = get().activeSceneId;
      if (cur && !aliveIds.has(cur)) {
        sceneLoadGeneration += 1;
        set({
          scenes,
          activeSceneId: null,
          loadingSceneId: null,
          entities: new Map(),
          relations: new Map(),
          groups: new Map(),
          issues: new Map(),
          attachments: new Map(),
          documents: [],
          selectedNarratives: [],
          selectedEntityIdsForGroup: new Set(),
          selection: { type: null, id: null },
          previewIssueId: null,
          recentlyCreatedEntityIds: new Set(),
          expandedParentIds: new Set(),
          relationLinkSourceEntityId: null,
          layoutStrategy: "cluster",
        });
        return;
      }
      set({ scenes });
    },

    async createSceneAndActivate(input) {
      const scene = await api.createScene(input);
      const sceneListItem = sceneWithZeroCounts(scene);
      set({ scenes: [...get().scenes.filter((existing) => existing.id !== scene.id), sceneListItem] });
      await get().loadSceneGraph(scene.id);
    },

    async loadSceneGraph(sceneId) {
      const generation = ++sceneLoadGeneration;
      set(sceneSwitchPendingPatch(sceneId));

      try {
        const { entities, relations, groups } = await api.getSceneGraphLite(sceneId);

        if (generation !== sceneLoadGeneration) return;

        set({
          activeSceneId: sceneId,
          loadingSceneId: null,
          entities: new Map(entities.map((entity) => [entity.id, entity])),
          relations: new Map(relations.map((relation) => [relation.id, relation])),
          groups: new Map(groups.map((group) => [group.id, group])),
          issues: new Map(),
          documents: [],
          attachments: new Map(),
          selectedNarratives: [],
          selectedEntityIdsForGroup: new Set(),
          selection: { type: null, id: null },
          previewIssueId: null,
          recentlyCreatedEntityIds: new Set(),
          expandedParentIds: new Set(),
          relationLinkSourceEntityId: null,
          layoutStrategy: "cluster",
        });

        void (async () => {
          const [fullGraph, issues, documents, attachmentsEnv] = await Promise.all([
            api.getSceneGraph(sceneId).catch(() => null),
            api.listIssues({ sceneId }).catch(() => [] as Issue[]),
            api.listDocuments({ sceneId }).catch(() => []),
            // Cite-2: pull attachments so citation viewers can resolve
            // doc_id → filename + mime without an extra fetch.
            listAttachments(sceneId).catch(() => ({
              items: [] as Attachment[],
              total: 0,
              total_bytes: 0,
            })),
          ]);

          if (generation !== sceneLoadGeneration || get().activeSceneId !== sceneId) return;

          const patch: Partial<PolicyGraphState> = {
            issues: new Map(issues.map((issue) => [issue.id, issue])),
            documents,
            attachments: new Map(attachmentsEnv.items.map((att) => [att.id, att])),
          };
          if (fullGraph) {
            patch.entities = new Map(fullGraph.entities.map((entity) => [entity.id, entity]));
            patch.relations = new Map(
              fullGraph.relations.map((relation) => [relation.id, relation]),
            );
            patch.groups = new Map(fullGraph.groups.map((group) => [group.id, group]));
          }
          set(patch);
        })();
      } catch (err) {
        if (generation !== sceneLoadGeneration) return;
        console.error("loadSceneGraph failed", err);
        if (err instanceof ApiError && err.errorCode === "SCENE_NOT_FOUND") {
          void get().loadScenes();
          set({
            activeSceneId: null,
            loadingSceneId: null,
            entities: new Map(),
            relations: new Map(),
            groups: new Map(),
            issues: new Map(),
            attachments: new Map(),
            documents: [],
            selectedNarratives: [],
            selectedEntityIdsForGroup: new Set(),
            selection: { type: null, id: null },
            previewIssueId: null,
            recentlyCreatedEntityIds: new Set(),
            expandedParentIds: new Set(),
            relationLinkSourceEntityId: null,
            layoutStrategy: "cluster",
            ...emptyAgentDraftState(),
          });
        } else {
          set({ activeSceneId: sceneId, loadingSceneId: null, layoutStrategy: "cluster" });
        }
      }
    },

    async renameScene(sceneId, name) {
      const trimmed = name.trim();
      if (!trimmed) throw new Error("场景名不能为空");
      const snapshot = get().scenes;
      const target = snapshot.find((s) => s.id === sceneId);
      if (!target) throw new Error(`scene ${sceneId} not found`);
      if (target.name === trimmed) return;
      // Optimistic — flip locally before the round trip so the input
      // doesn't feel laggy. Roll back on failure.
      set({
        scenes: snapshot.map((s) =>
          s.id === sceneId ? { ...s, name: trimmed } : s,
        ),
      });
      try {
        const updated = await api.updateScene(sceneId, { name: trimmed });
        set({
          scenes: get().scenes.map((s) =>
            s.id === sceneId
              ? {
                  ...updated,
                  entity_count: s.entity_count,
                  relation_count: s.relation_count,
                }
              : s,
          ),
        });
      } catch (err) {
        set({ scenes: snapshot });
        throw err;
      }
    },

    async deleteScene(sceneId) {
      if (sceneDeleteInFlight.has(sceneId)) {
        return;
      }
      sceneDeleteInFlight.add(sceneId);
      const snapshot = get().scenes;
      const wasActive = get().activeSceneId === sceneId;
      try {
        await api.deleteScene(sceneId);
        set({ scenes: snapshot.filter((scene) => scene.id !== sceneId) });
        if (wasActive) {
          sceneLoadGeneration += 1;
          set({
            activeSceneId: null,
            loadingSceneId: null,
            entities: new Map(),
            relations: new Map(),
            groups: new Map(),
            issues: new Map(),
            attachments: new Map(),
            selection: { type: null, id: null },
            previewIssueId: null,
            recentlyCreatedEntityIds: new Set(),
            layoutStrategy: "cluster",
          });
        }
        try {
          await get().loadScenes();
        } catch (err) {
          console.error("loadScenes after deleteScene failed", err);
        }
      } catch (err) {
        set({ scenes: snapshot });
        throw err;
      } finally {
        sceneDeleteInFlight.delete(sceneId);
      }
    },

    async loadIssuesForScene(sceneId) {
      try {
        const issues = await api.listIssues({ sceneId });
        if (get().activeSceneId === sceneId) {
          set({ issues: new Map(issues.map((i) => [i.id, i])) });
        }
      } catch (err) {
        console.error("loadIssuesForScene failed", err);
      }
    },

    async createIssue(input) {
      const real = await api.createIssue(input);
      if (get().activeSceneId === real.scene_id) {
        set({ issues: new Map(get().issues).set(real.id, real) });
      }
      get().bumpRevisions();
      return real;
    },

    async updateIssue(id, patch) {
      const real = await api.updateIssue(id, patch);
      set({ issues: new Map(get().issues).set(real.id, real) });
      get().bumpRevisions();
      return real;
    },

    async deleteIssue(id) {
      const snapshot = get().issues;
      const next = new Map(snapshot);
      next.delete(id);
      const patch: Partial<PolicyGraphState> = { issues: next };
      if (get().previewIssueId === id) patch.previewIssueId = null;
      set(patch);
      try {
        await api.deleteIssue(id);
        get().bumpRevisions();
      } catch (err) {
        set({ issues: snapshot });
        throw err;
      }
    },

    async loadNarrativesForSelection() {
      const { activeSceneId, selection } = get();
      if ((selection.type !== "entity" && selection.type !== "relation") || !selection.id) {
        set({ selectedNarratives: [] });
        return;
      }

      const narratives = await api.listNarratives({
        parentType: selection.type,
        parentId: selection.id,
        sceneId: activeSceneId ?? undefined,
      });
      set({ selectedNarratives: narratives });
    },

    async createEntity(input) {
      const tempId = `temp-${crypto.randomUUID()}`;
      const optimistic = {
        ...input,
        id: tempId,
        aliases: [],
        attributes: {},
        tags: [],
        schema_version: 1,
        deleted_at: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      } as unknown as Entity;
      const snapshot = get().entities;
      const recentSnapshot = get().recentlyCreatedEntityIds;
      set({
        entities: new Map(snapshot).set(tempId, optimistic),
        recentlyCreatedEntityIds: new Set(recentSnapshot).add(tempId),
      });

      try {
        const real = await api.createEntity(input);
        const next = new Map(get().entities);
        next.delete(tempId);
        next.set(real.id, real);
        const nextRecent = new Set(get().recentlyCreatedEntityIds);
        nextRecent.delete(tempId);
        nextRecent.add(real.id);
        set({
          entities: next,
          recentlyCreatedEntityIds: nextRecent,
          selection: { type: "entity", id: real.id },
        });
        get().bumpRevisions();
        return real;
      } catch (err) {
        const rollback = new Set(get().recentlyCreatedEntityIds);
        rollback.delete(tempId);
        set({ entities: snapshot, recentlyCreatedEntityIds: rollback });
        throw err;
      }
    },

    async updateEntity(id, patch) {
      const snapshot = get().entities;
      const current = snapshot.get(id);
      if (!current) throw new Error(`updateEntity: id ${id} not in store`);
      const optimistic = {
        ...current,
        ...patch,
        updated_at: new Date().toISOString(),
      } as unknown as Entity;
      set({ entities: new Map(snapshot).set(id, optimistic) });

      try {
        const real = await api.updateEntity(id, patch);
        set({ entities: new Map(get().entities).set(id, real) });
        get().bumpRevisions();
        return real;
      } catch (err) {
        set({ entities: snapshot });
        throw err;
      }
    },

    async deleteEntity(id) {
      const snapshot = get().entities;
      const selectionSnapshot = get().selection;
      const next = new Map(snapshot);
      next.delete(id);
      set({
        entities: next,
        selection: clearMatchingSelection(selectionSnapshot, "entity", id),
      });
      try {
        await api.deleteEntity(id);
        get().bumpRevisions();
      } catch (err) {
        set({ entities: snapshot, selection: selectionSnapshot });
        throw err;
      }
    },

    async createRelation(input) {
      const tempId = `temp-${crypto.randomUUID()}`;
      const optimistic = {
        ...input,
        id: tempId,
        attributes: {},
        tags: [],
        schema_version: 1,
        deleted_at: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      } as unknown as Relation;
      const snapshot = get().relations;
      set({ relations: new Map(snapshot).set(tempId, optimistic) });

      try {
        const real = await api.createRelation(input);
        const next = new Map(get().relations);
        next.delete(tempId);
        next.set(real.id, real);
        set({ relations: next });
        get().bumpRevisions();
        return real;
      } catch (err) {
        set({ relations: snapshot });
        throw err;
      }
    },

    async updateRelation(id, patch) {
      const snapshot = get().relations;
      const current = snapshot.get(id);
      if (!current) throw new Error(`updateRelation: id ${id} not in store`);
      const optimistic = {
        ...current,
        ...patch,
        updated_at: new Date().toISOString(),
      } as unknown as Relation;
      set({ relations: new Map(snapshot).set(id, optimistic) });

      try {
        const real = await api.updateRelation(id, patch);
        set({ relations: new Map(get().relations).set(id, real) });
        get().bumpRevisions();
        return real;
      } catch (err) {
        set({ relations: snapshot });
        throw err;
      }
    },

    async deleteRelation(id) {
      const snapshot = get().relations;
      const selectionSnapshot = get().selection;
      const next = new Map(snapshot);
      next.delete(id);
      set({
        relations: next,
        selection: clearMatchingSelection(selectionSnapshot, "relation", id),
      });
      try {
        await api.deleteRelation(id);
        get().bumpRevisions();
      } catch (err) {
        set({ relations: snapshot, selection: selectionSnapshot });
        throw err;
      }
    },

    async createGroup(input) {
      const tempId = `temp-${crypto.randomUUID()}`;
      const optimistic = {
        ...input,
        id: tempId,
        attributes: {},
        tags: [],
        schema_version: 1,
        deleted_at: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      } as unknown as Group;
      const snapshot = get().groups;
      set({ groups: new Map(snapshot).set(tempId, optimistic) });

      try {
        const real = await api.createGroup(input);
        const next = new Map(get().groups);
        next.delete(tempId);
        next.set(real.id, real);
        set({ groups: next });
        get().bumpRevisions();
        return real;
      } catch (err) {
        set({ groups: snapshot });
        throw err;
      }
    },

    async updateGroup(id, patch) {
      const snapshot = get().groups;
      const current = snapshot.get(id);
      if (!current) throw new Error(`updateGroup: id ${id} not in store`);
      const optimistic = {
        ...current,
        ...patch,
        updated_at: new Date().toISOString(),
      } as unknown as Group;
      set({ groups: new Map(snapshot).set(id, optimistic) });

      try {
        const real = await api.updateGroup(id, patch);
        set({ groups: new Map(get().groups).set(id, real) });
        get().bumpRevisions();
        return real;
      } catch (err) {
        set({ groups: snapshot });
        throw err;
      }
    },

    async deleteGroup(id) {
      const snapshot = get().groups;
      const selectionSnapshot = get().selection;
      const next = new Map(snapshot);
      next.delete(id);
      set({
        groups: next,
        selection: clearMatchingSelection(selectionSnapshot, "group", id),
      });
      try {
        await api.deleteGroup(id);
        get().bumpRevisions();
      } catch (err) {
        set({ groups: snapshot, selection: selectionSnapshot });
        throw err;
      }
    },

    setAgentDraftSession(sessionId) {
      set({
        agentDraftSessionId: sessionId,
        draftEntityIds: new Set(),
        draftRelationIds: new Set(),
        draftGroupIds: new Set(),
        draftIssueIds: new Set(),
        draftSolutionIds: new Set(),
        draftSolutionById: new Map<string, DraftSolutionPayload>(),
        tombstonedEntityIds: new Set(),
        tombstonedRelationIds: new Set(),
        tombstonedGroupIds: new Set(),
        tombstonedIssueIds: new Set(),
        tombstonedSolutionIds: new Set(),
        replacedEntityIds: new Set(),
        replacedRelationIds: new Set(),
        replacedGroupIds: new Set(),
        replacedIssueIds: new Set(),
        replacedSolutionIds: new Set(),
      });
    },

    clearAgentDrafts() {
      // Drop only the bookkeeping sets — the entities/relations/groups
      // Maps are authoritative from the server reload that the chat
      // panel runs immediately before this. Touching the Maps here was
      // the source of the "approved drafts vanish from canvas" bug:
      // a pure-add draft kept its id after commit (server returns it
      // as committed), but draftEntityIds still held that id, so the
      // map cleanup deleted the now-committed row right after the
      // reload had pulled it in.
      set({
        draftEntityIds: new Set(),
        draftRelationIds: new Set(),
        draftGroupIds: new Set(),
        draftIssueIds: new Set(),
        draftSolutionIds: new Set(),
        draftSolutionById: new Map<string, DraftSolutionPayload>(),
        tombstonedEntityIds: new Set(),
        tombstonedRelationIds: new Set(),
        tombstonedGroupIds: new Set(),
        tombstonedIssueIds: new Set(),
        tombstonedSolutionIds: new Set(),
        replacedEntityIds: new Set(),
        replacedRelationIds: new Set(),
        replacedGroupIds: new Set(),
        replacedIssueIds: new Set(),
        replacedSolutionIds: new Set(),
      });
    },

    applyAgentDraftEvent(event) {
      applyDraftEventInline(get, set, event);
    },
  }));
}

/**
 * Apply one SSE draft_* event to store state. Pulled out of the factory
 * so the same logic can be unit-tested without spinning up an ApiClient.
 *
 * Three operation classes per domain (entity/relation/group):
 *   *_added   → row inserted into Map; id added to draftIds.
 *   *_updated → if `draft_replaces_id` is set, the original committed id
 *               is moved into replacedIds AND the new draft is inserted
 *               into the Map; if not set (= the agent updated its own
 *               pure-add), we update the existing draft row in place.
 *   *_deleted → if the id is a draft we own (in draftIds), drop it; else
 *               it's the original committed id that was tombstoned —
 *               add to tombstonedIds. The visible-* selectors filter
 *               both classes out so the row visually disappears.
 *
 * Issue + solution events update only the underlying Map (no canvas
 * impact) — the issues panel pulls from `issues` directly.
 */
function applyDraftEventInline(
  get: () => PolicyGraphState,
  set: (partial: Partial<PolicyGraphState>) => void,
  event: AgentDraftEvent,
): void {
  const s = get();
  // Scene isolation guard: if the event carries a session id and that
  // session is NOT the one currently bound to the canvas, drop it.
  // Stops a stale SSE from a previously-active scene from mutating the
  // overlay state of the now-active scene. Deleted-event variants don't
  // carry session id (just {type, id}); those are passed through —
  // their no-op behavior is safe when the id isn't in current state.
  const eventSessionId = "draft_session_id" in event ? event.draft_session_id : null;
  if (
    eventSessionId &&
    s.agentDraftSessionId &&
    eventSessionId !== s.agentDraftSessionId
  ) {
    return;
  }
  switch (event.type) {
    case "draft_entity_added":
    case "draft_entity_updated": {
      const entity = {
        id: event.id,
        label: event.label,
        node_kind: event.node_kind,
        actor_type: event.actor_type,
        secondary_actor_types: event.secondary_actor_types ?? [],
        description_short: event.description_short,
        aliases: event.aliases,
        attributes: event.attributes,
        tags: event.tags,
        citations: event.citations ?? [],
        source_refs: [],
        created_via: "llm_agent",
        schema_version: 1,
        deleted_at: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      } as unknown as Entity;
      const nextEntities = new Map(s.entities).set(entity.id, entity);
      const nextDraftIds = new Set(s.draftEntityIds).add(entity.id);
      const nextReplaced = event.draft_replaces_id
        ? new Set(s.replacedEntityIds).add(event.draft_replaces_id)
        : s.replacedEntityIds;
      set({
        entities: nextEntities,
        draftEntityIds: nextDraftIds,
        replacedEntityIds: nextReplaced,
      });
      break;
    }
    case "draft_entity_deleted": {
      // If `event.id` is a draft we own, drop the draft row outright;
      // otherwise it's a committed id tombstoned by the agent.
      if (s.draftEntityIds.has(event.id)) {
        const next = new Map(s.entities);
        next.delete(event.id);
        const nextIds = new Set(s.draftEntityIds);
        nextIds.delete(event.id);
        set({ entities: next, draftEntityIds: nextIds });
      } else {
        set({ tombstonedEntityIds: new Set(s.tombstonedEntityIds).add(event.id) });
      }
      break;
    }
    case "draft_relation_added":
    case "draft_relation_updated": {
      const relation = {
        id: event.id,
        label: event.label,
        interaction_type: event.interaction_type,
        direction: event.direction,
        src_id: event.src_id,
        dst_id: event.dst_id,
        scene_ids: event.scene_ids,
        description_short: event.description_short,
        attributes: event.attributes,
        tags: event.tags,
        citations: event.citations ?? [],
        source_refs: [],
        created_via: "llm_agent",
        schema_version: 1,
        deleted_at: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      } as unknown as Relation;
      const nextRelations = new Map(s.relations).set(relation.id, relation);
      const nextDraftIds = new Set(s.draftRelationIds).add(relation.id);
      const nextReplaced = event.draft_replaces_id
        ? new Set(s.replacedRelationIds).add(event.draft_replaces_id)
        : s.replacedRelationIds;
      set({
        relations: nextRelations,
        draftRelationIds: nextDraftIds,
        replacedRelationIds: nextReplaced,
      });
      break;
    }
    case "draft_relation_deleted": {
      if (s.draftRelationIds.has(event.id)) {
        const next = new Map(s.relations);
        next.delete(event.id);
        const nextIds = new Set(s.draftRelationIds);
        nextIds.delete(event.id);
        set({ relations: next, draftRelationIds: nextIds });
      } else {
        set({ tombstonedRelationIds: new Set(s.tombstonedRelationIds).add(event.id) });
      }
      break;
    }
    case "draft_group_added":
    case "draft_group_updated": {
      const group = {
        id: event.id,
        label: event.label,
        semantic_type: event.semantic_type,
        member_node_ids: event.member_node_ids,
        scene_ids: event.scene_ids,
        description: event.description,
        source_refs: [],
        created_via: "llm_agent",
        schema_version: 1,
        attributes: {},
        tags: [],
        deleted_at: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      } as unknown as Group;
      const nextGroups = new Map(s.groups).set(group.id, group);
      const nextDraftIds = new Set(s.draftGroupIds).add(group.id);
      const nextReplaced = event.draft_replaces_id
        ? new Set(s.replacedGroupIds).add(event.draft_replaces_id)
        : s.replacedGroupIds;
      set({
        groups: nextGroups,
        draftGroupIds: nextDraftIds,
        replacedGroupIds: nextReplaced,
      });
      break;
    }
    case "draft_group_deleted": {
      if (s.draftGroupIds.has(event.id)) {
        const next = new Map(s.groups);
        next.delete(event.id);
        const nextIds = new Set(s.draftGroupIds);
        nextIds.delete(event.id);
        set({ groups: next, draftGroupIds: nextIds });
      } else {
        set({ tombstonedGroupIds: new Set(s.tombstonedGroupIds).add(event.id) });
      }
      break;
    }
    case "draft_issue_added":
    case "draft_issue_updated": {
      const issue = {
        id: event.id,
        scene_id: event.scene_id,
        label: event.label,
        severity: event.severity,
        status: event.status,
        description: event.description,
        anchored_entity_ids: event.anchored_entity_ids,
        anchored_relation_ids: event.anchored_relation_ids,
        source_doc_ids: event.source_doc_ids ?? [],
        resolution_notes: event.resolution_notes,
        source_refs: [],
        created_via: "llm_agent",
        attributes: event.attributes ?? {},
        tags: event.tags ?? [],
        extra: {},
        citations: event.citations ?? [],
        solutions: [],
        schema_version: 1,
        deleted_at: null,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      } as unknown as Issue;
      const nextIssues = new Map(s.issues).set(issue.id, issue);
      const nextDraftIds = new Set(s.draftIssueIds).add(event.id);
      const nextReplaced = event.draft_replaces_id
        ? new Set(s.replacedIssueIds).add(event.draft_replaces_id)
        : s.replacedIssueIds;
      set({ issues: nextIssues, draftIssueIds: nextDraftIds, replacedIssueIds: nextReplaced });
      break;
    }
    case "draft_solution_added":
    case "draft_solution_updated": {
      const nextDraftIds = new Set(s.draftSolutionIds).add(event.id);
      const nextReplaced = event.draft_replaces_id
        ? new Set(s.replacedSolutionIds).add(event.draft_replaces_id)
        : s.replacedSolutionIds;
      const payload: DraftSolutionPayload = {
        id: event.id,
        issue_id: event.issue_id,
        label: event.label,
        description: event.description,
        status: event.status,
        source_doc_ids: event.source_doc_ids ?? [],
        citations: event.citations ?? [],
        attributes: event.attributes ?? {},
        tags: event.tags ?? [],
        draft_session_id: event.draft_session_id,
        draft_replaces_id: event.draft_replaces_id,
        draft_pending_delete: event.draft_pending_delete,
      };
      const nextMap = new Map(s.draftSolutionById).set(event.id, payload);
      set({
        draftSolutionIds: nextDraftIds,
        replacedSolutionIds: nextReplaced,
        draftSolutionById: nextMap,
      });
      break;
    }
    case "draft_solution_deleted": {
      if (s.draftSolutionIds.has(event.id)) {
        const nextIds = new Set(s.draftSolutionIds);
        nextIds.delete(event.id);
        const nextMap = new Map(s.draftSolutionById);
        nextMap.delete(event.id);
        set({ draftSolutionIds: nextIds, draftSolutionById: nextMap });
      } else {
        set({
          tombstonedSolutionIds: new Set(s.tombstonedSolutionIds).add(event.id),
        });
      }
      break;
    }
  }
}
