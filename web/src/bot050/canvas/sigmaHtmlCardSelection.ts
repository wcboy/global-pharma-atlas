import type { ReactFlowGraphSeed } from "./buildReactFlowSeedFromRenderModel";
import { SIGMA_HTML_CARD_NODE_LIMIT } from "./canvasConstants";
import type { HighlightSets } from "./highlight";

type SigmaHtmlCardNode = ReactFlowGraphSeed["mergedNodes"][number];

function htmlCardRank(node: SigmaHtmlCardNode): number {
  const degree = node.data.relationshipDegree ?? 0;
  const anchors = node.data.issueAnchors?.length ?? 0;
  const subEntities =
    node.data.visibleSubEntityCount ?? node.data.entity.sub_entity_ids?.length ?? 0;
  const tier = node.data.relationshipSizeTier ?? 1;
  return anchors * 100_000 + subEntities * 1_000 + degree * 10 + tier;
}

export function selectSigmaHtmlCardNodes(
  nodes: readonly SigmaHtmlCardNode[],
  highlightSets: HighlightSets | null = null,
  limit = SIGMA_HTML_CARD_NODE_LIMIT,
): SigmaHtmlCardNode[] {
  if (nodes.length <= limit) return [...nodes];

  const forcedIds = new Set<string>();
  if (highlightSets?.nodes) {
    for (const id of highlightSets.nodes) forcedIds.add(id);
  }

  const ranked = [...nodes].sort((a, b) => {
    const rankDelta = htmlCardRank(b) - htmlCardRank(a);
    if (rankDelta !== 0) return rankDelta;
    return a.id.localeCompare(b.id);
  });

  const keepIds = new Set<string>();
  for (const node of ranked) {
    if (forcedIds.has(node.id)) keepIds.add(node.id);
  }
  for (const node of ranked) {
    if (keepIds.size >= limit) break;
    keepIds.add(node.id);
  }

  return nodes.filter((node) => keepIds.has(node.id));
}
