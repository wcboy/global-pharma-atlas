import type { Entity, Group, PolicyGraphState, Relation } from "./types";

/**
 * Visible relations = those whose `scene_ids` includes the active scene,
 * minus this-session's draft tombstones (committed relations the agent
 * has marked for deletion) and replaced originals (committed rows whose
 * content is being overlaid by an in-flight draft).
 *
 * Pure-add and replacement DRAFTS are kept in the store under their own
 * ids and stay visible — the canvas dashes them via the per-row
 * `isDraft` flag.
 */
export function selectVisibleRelations(state: PolicyGraphState): Relation[] {
  const sceneId = state.activeSceneId;
  if (!sceneId) return [];
  return Array.from(state.relations.values()).filter((r) => {
    if (!r.scene_ids?.includes(sceneId)) return false;
    if (state.tombstonedRelationIds.has(r.id)) return false;
    if (state.replacedRelationIds.has(r.id)) return false;
    return true;
  });
}

/**
 * Visible entities = those referenced as src/dst by any visible relation,
 * plus any entity the user just created in this session, plus this
 * session's draft entities (which may not yet have any relation wired
 * to them). Tombstoned/replaced ids are excluded — see
 * `selectVisibleRelations` for the same logic.
 */
export function selectVisibleEntities(state: PolicyGraphState): Entity[] {
  const ids = new Set<string>();
  for (const r of selectVisibleRelations(state)) {
    if (r.src_id) ids.add(r.src_id);
    if (r.dst_id) ids.add(r.dst_id);
  }
  for (const id of state.recentlyCreatedEntityIds) {
    ids.add(id);
  }
  for (const id of state.draftEntityIds) {
    ids.add(id);
  }
  const out: Entity[] = [];
  for (const id of ids) {
    if (state.tombstonedEntityIds.has(id)) continue;
    if (state.replacedEntityIds.has(id)) continue;
    const e = state.entities.get(id);
    if (e && !isPostprocessCategoryParent(e)) out.push(e);
  }
  return out;
}

/**
 * Visible groups = those scoped to the active scene, minus
 * tombstoned/replaced ids.
 */
export function selectVisibleGroups(state: PolicyGraphState): Group[] {
  const sceneId = state.activeSceneId;
  if (!sceneId) return [];
  return Array.from(state.groups.values()).filter((g) => {
    if (!g.scene_ids?.includes(sceneId)) return false;
    if (state.tombstonedGroupIds.has(g.id)) return false;
    if (state.replacedGroupIds.has(g.id)) return false;
    return true;
  });
}

export interface ContainmentEdge {
  parent: string;
  child: string;
}

interface EndpointCandidate {
  id: string;
  inherited: boolean;
}

interface ProjectedRelation {
  src_id: string;
  dst_id: string;
  inherited: boolean;
  summary?: boolean;
}

function uniqEntitiesById(entities: Entity[]): Entity[] {
  const seen = new Set<string>();
  const out: Entity[] = [];
  for (const e of entities) {
    if (seen.has(e.id)) continue;
    seen.add(e.id);
    out.push(e);
  }
  return out;
}

function uniqRelationsById(relations: Relation[]): Relation[] {
  const seen = new Set<string>();
  const out: Relation[] = [];
  for (const r of relations) {
    if (seen.has(r.id)) continue;
    seen.add(r.id);
    out.push(r);
  }
  return out;
}

function isPostprocessCategoryParent(entity: Entity): boolean {
  return entity.attributes?.postprocess_role === "category_parent";
}

function relationTouchesPostprocessCategoryParent(
  relation: Relation,
  entities: ReadonlyMap<string, Entity>,
): boolean {
  const src = entities.get(relation.src_id);
  const dst = entities.get(relation.dst_id);
  return Boolean(
    (src && isPostprocessCategoryParent(src)) ||
      (dst && isPostprocessCategoryParent(dst)),
  );
}

function stableStringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return Array.from(new Set(value.map((item) => String(item))));
}

function sceneScopedSubEntityIds(entity: Entity, sceneId: string | null): string[] {
  const fallback = stableStringList(entity.sub_entity_ids ?? []);
  if (!sceneId) return fallback;
  const childIdsByScene = entity.attributes?.postprocess_child_ids_by_scene;
  if (
    childIdsByScene &&
    typeof childIdsByScene === "object" &&
    !Array.isArray(childIdsByScene) &&
    sceneId in childIdsByScene
  ) {
    return stableStringList((childIdsByScene as Record<string, unknown>)[sceneId]);
  }
  return fallback;
}

function hasSceneScopedPostprocessParent(entity: Entity, sceneId: string | null): boolean {
  if (!sceneId) return false;
  const sceneIds = entity.attributes?.postprocess_scene_ids;
  if (!Array.isArray(sceneIds) || !sceneIds.includes(sceneId)) return false;
  return sceneScopedSubEntityIds(entity, sceneId).length > 0;
}

export interface DisplayGraph {
  /** Entities the canvas should render — already filtered for collapsed
   * children whose parent owns them. */
  entities: Entity[];
  /** Relations rewritten so any endpoint that points at a hidden child
   * is replaced with the child's parent (inheritance). Sibling-to-sibling
   * relations that collapse to self-loops are dropped. */
  relations: Relation[];
  /** parent → child for every expanded parent that still has a visible
   * child. Drawn as dashed visual links so the user sees the nesting. */
  containmentEdges: ContainmentEdge[];
  /** child → parent map restricted to the base visible entity set;
   * exposed for the canvas highlight layer (selecting an expanded parent
   * also highlights its visible children). */
  childToParent: Map<string, string>;
  /** parent → current-scene children loaded into the canvas base set.
   * Postprocess parents can have global `sub_entity_ids`; this map keeps
   * the canvas count and expand behavior scene-scoped. */
  childIdsByParent?: Map<string, string[]>;
}

/**
 * Slice K — single source of truth for the canvas' rendered graph after
 * applying sub-entity collapse. Combines `selectVisibleEntities` and
 * `selectVisibleRelations` then projects collapse/expand on top.
 *
 * Algorithm:
 * 1. Build the base visible-entity set the way the existing selectors
 *    do (relation endpoints ∪ recentlyCreated ∪ drafts) − tombstoned −
 *    replaced.
 * 2. Build childToParent only among entities in the base set so a child
 *    whose parent is not in this scene stays visible by default.
 * 3. Hide children only when none of their parents is expanded.
 * 4. Project relations for every visible endpoint candidate: expanded
 *    parents keep native child edges, while still-collapsed parents also
 *    inherit those same child edges. When an expanded parent's child
 *    reaches another collapsed parent, keep a parent-to-parent summary
 *    edge too so the expanded parent still inherits cross-cluster context.
 *    Drop self-loops (siblings collapsing to the same parent).
 * 5. Emit one containment edge per (expanded parent, visible child).
 */
export function selectDisplayGraph(state: PolicyGraphState): DisplayGraph {
  const baseRelations = selectVisibleRelations(state).filter(
    (relation) => !relationTouchesPostprocessCategoryParent(relation, state.entities),
  );
  const baseEntities = selectVisibleEntities(state);
  const baseEntityIds = new Set(baseEntities.map((e) => e.id));

  function addBaseEntity(entity: Entity): void {
    if (baseEntityIds.has(entity.id)) return;
    if (state.tombstonedEntityIds.has(entity.id)) return;
    if (state.replacedEntityIds.has(entity.id)) return;
    if (isPostprocessCategoryParent(entity)) return;
    baseEntities.push(entity);
    baseEntityIds.add(entity.id);
  }

  for (const entity of state.entities.values()) {
    if (isPostprocessCategoryParent(entity)) continue;
    if (!hasSceneScopedPostprocessParent(entity, state.activeSceneId)) continue;
    const childIds = sceneScopedSubEntityIds(entity, state.activeSceneId);
    const loadedChildEntities = childIds
      .map((childId) => state.entities.get(childId))
      .filter((child): child is Entity => Boolean(child));
    if (loadedChildEntities.length === 0) continue;
    addBaseEntity(entity);
    for (const child of loadedChildEntities) addBaseEntity(child);
  }

  const childIdsByParent = new Map<string, string[]>();
  const childToParents = new Map<string, string[]>();
  const childToParent = new Map<string, string>();
  for (const parent of baseEntities) {
    const children = sceneScopedSubEntityIds(parent, state.activeSceneId)
      .filter((cid) => cid !== parent.id && baseEntityIds.has(cid));
    if (children.length > 0) {
      childIdsByParent.set(parent.id, children);
    }
    for (const cid of children) {
      if (!childToParent.has(cid)) {
        childToParent.set(cid, parent.id);
      }
      const parents = childToParents.get(cid) ?? [];
      if (!parents.includes(parent.id)) {
        childToParents.set(cid, [...parents, parent.id]);
      }
    }
  }

  const expanded = state.expandedParentIds;
  const collapsedParentIds = new Set<string>();
  const hiddenChildIds = new Set<string>();
  for (const [child, parents] of childToParents.entries()) {
    if (!parents.some((parent) => expanded.has(parent))) hiddenChildIds.add(child);
  }
  for (const parentId of childIdsByParent.keys()) {
    if (!expanded.has(parentId)) collapsedParentIds.add(parentId);
  }

  const entities = baseEntities.filter((e) => !hiddenChildIds.has(e.id));

  function endpointCandidates(id: string): EndpointCandidate[] {
    const parents = childToParents.get(id);
    if (!parents || parents.length === 0) return [{ id, inherited: false }];

    const candidates: EndpointCandidate[] = [];
    if (parents.some((parentId) => expanded.has(parentId))) {
      candidates.push({ id, inherited: false });
    }
    for (const parentId of parents) {
      if (!expanded.has(parentId)) candidates.push({ id: parentId, inherited: true });
    }
    return candidates;
  }

  function expandedParentsForEndpoint(id: string): string[] {
    return (childToParents.get(id) ?? []).filter((parentId) => expanded.has(parentId));
  }

  function projectedRelationId(relation: Relation, projected: ProjectedRelation, useOriginalId: boolean): string {
    if (useOriginalId) return relation.id;
    return `${relation.id}::inherit::${projected.src_id}->${projected.dst_id}`;
  }

  const relations: Relation[] = [];
  for (const r of baseRelations) {
    const projected: ProjectedRelation[] = [];
    const projectedPairKeys = new Set<string>();

    function addProjectedRelation(projectedRelation: ProjectedRelation): void {
      if (projectedRelation.src_id === projectedRelation.dst_id) return; // sibling-to-sibling collapse -> self-loop
      const pairKey = `${projectedRelation.src_id}\u0000${projectedRelation.dst_id}`;
      if (projectedPairKeys.has(pairKey)) return;
      projectedPairKeys.add(pairKey);
      projected.push(projectedRelation);
    }

    const srcCandidates = endpointCandidates(r.src_id);
    const dstCandidates = endpointCandidates(r.dst_id);
    for (const src of srcCandidates) {
      for (const dst of dstCandidates) {
        addProjectedRelation({
          src_id: src.id,
          dst_id: dst.id,
          inherited: src.inherited || dst.inherited,
        });
      }
    }

    for (const parentId of expandedParentsForEndpoint(r.src_id)) {
      for (const dst of dstCandidates) {
        if (!collapsedParentIds.has(dst.id)) continue;
        addProjectedRelation({
          src_id: parentId,
          dst_id: dst.id,
          inherited: true,
          summary: true,
        });
      }
    }

    for (const src of srcCandidates) {
      if (!collapsedParentIds.has(src.id)) continue;
      for (const parentId of expandedParentsForEndpoint(r.dst_id)) {
        addProjectedRelation({
          src_id: src.id,
          dst_id: parentId,
          inherited: true,
          summary: true,
        });
      }
    }

    let originalIdUsed = false;
    const hasDetailedNativeProjection = projected.some(
      (item) => !item.summary && !item.inherited,
    );
    for (const projectedRelation of projected) {
      const isNative =
        !projectedRelation.inherited &&
        projectedRelation.src_id === r.src_id &&
        projectedRelation.dst_id === r.dst_id;
      const useOriginalId =
        !originalIdUsed &&
        !projectedRelation.summary &&
        (isNative || !hasDetailedNativeProjection);
      const id = projectedRelationId(r, projectedRelation, useOriginalId);
      if (useOriginalId) originalIdUsed = true;
      if (id === r.id && projectedRelation.src_id === r.src_id && projectedRelation.dst_id === r.dst_id) {
        relations.push(r);
      } else {
        relations.push({
          ...r,
          id,
          src_id: projectedRelation.src_id,
          dst_id: projectedRelation.dst_id,
        });
      }
    }
  }

  const containmentEdges: ContainmentEdge[] = [];
  for (const parentId of expanded) {
    for (const cid of childIdsByParent.get(parentId) ?? []) {
      if (baseEntityIds.has(cid) && !hiddenChildIds.has(cid)) {
        containmentEdges.push({ parent: parentId, child: cid });
      }
    }
  }

  return {
    entities: uniqEntitiesById(entities),
    relations: uniqRelationsById(relations),
    containmentEdges,
    childToParent,
    childIdsByParent,
  };
}
