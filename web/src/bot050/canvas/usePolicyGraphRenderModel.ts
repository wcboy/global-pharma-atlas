import { useMemo } from "react";
import { useStore } from "zustand";
import { useShallow } from "zustand/react/shallow";
import { usePolicyGraphStore } from "../context/policyGraphStoreContext";
import { selectDisplayGraph, selectVisibleGroups } from "../store";
import type { PolicyGraphRenderModel } from "./graphRenderModel";
import { buildIssueAnchorMaps } from "./issueVisuals";

/**
 * Single subscription surface for the policy graph canvas: `selectDisplayGraph`
 * inputs, visible groups, drafts, selection, issues → {@link PolicyGraphRenderModel}.
 *
 * Keeps `selectDisplayGraph` inside `useMemo` on stable raw store fields to avoid
 * the rewrite-loop described in `PolicyGraphCanvas`.
 */
export function usePolicyGraphRenderModel(): PolicyGraphRenderModel {
  const store = usePolicyGraphStore();

  const rawInputs = useStore(
    store,
    useShallow((s) => ({
      entities: s.entities,
      relations: s.relations,
      groups: s.groups,
      activeSceneId: s.activeSceneId,
      expandedParentIds: s.expandedParentIds,
      tombstonedEntityIds: s.tombstonedEntityIds,
      tombstonedRelationIds: s.tombstonedRelationIds,
      tombstonedGroupIds: s.tombstonedGroupIds,
      replacedEntityIds: s.replacedEntityIds,
      replacedRelationIds: s.replacedRelationIds,
      replacedGroupIds: s.replacedGroupIds,
      recentlyCreatedEntityIds: s.recentlyCreatedEntityIds,
      draftEntityIds: s.draftEntityIds,
    })),
  );

  const displayGraph = useMemo(
    () =>
      selectDisplayGraph(
        rawInputs as unknown as Parameters<typeof selectDisplayGraph>[0],
      ),
    [rawInputs],
  );

  const groups = useStore(store, useShallow(selectVisibleGroups));
  const activeSceneId = useStore(store, (s) => s.activeSceneId);
  const issuesMap = useStore(store, (s) => s.issues);
  const selection = useStore(store, (s) => s.selection);
  const draftEntityIds = useStore(store, (s) => s.draftEntityIds);
  const draftRelationIds = useStore(store, (s) => s.draftRelationIds);
  const draftGroupIds = useStore(store, (s) => s.draftGroupIds);
  const layoutNonce = useStore(store, (s) => s.layoutNonce);
  const layoutStrategy = useStore(store, (s) => s.layoutStrategy);
  const expandedParentIds = useStore(store, (s) => s.expandedParentIds);

  const issuesArr = useMemo(() => Array.from(issuesMap.values()), [issuesMap]);
  const anchorMaps = useMemo(() => buildIssueAnchorMaps(issuesArr), [issuesArr]);

  const issueSelectionAnchorIds = useMemo(() => {
    if (selection.type !== "issue" || !selection.id) {
      return { entities: new Set<string>(), relations: new Set<string>() };
    }
    const issue = issuesMap.get(selection.id);
    if (!issue) return { entities: new Set<string>(), relations: new Set<string>() };
    return {
      entities: new Set(issue.anchored_entity_ids),
      relations: new Set(issue.anchored_relation_ids),
    };
  }, [selection, issuesMap]);

  return useMemo(
    (): PolicyGraphRenderModel => ({
      activeSceneId,
      displayGraph,
      groups,
      selection,
      draftEntityIds,
      draftRelationIds,
      draftGroupIds,
      layoutNonce,
      layoutStrategy,
      expandedParentIds,
      issues: issuesMap,
      anchorMaps,
      issueSelectionAnchorIds,
    }),
    [
      activeSceneId,
      displayGraph,
      groups,
      selection,
      draftEntityIds,
      draftRelationIds,
      draftGroupIds,
      layoutNonce,
      layoutStrategy,
      expandedParentIds,
      issuesMap,
      anchorMaps,
      issueSelectionAnchorIds,
    ],
  );
}
