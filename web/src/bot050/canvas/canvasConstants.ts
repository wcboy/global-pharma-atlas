/** Same cap as React Flow `PolicyGraphCanvas` — MiniMap is heavy for huge graphs. */
export const MINIMAP_MAX_GRAPH_ELEMENTS = 110;

/** Dense scenes keep all WebGL nodes, but cap expensive HTML card DOM on first render. */
export const SIGMA_HTML_CARD_NODE_LIMIT = 260;

/**
 * Sigma HTML node card (graph coordinates), centered on the same anchor as RF
 * (`LAYOUT_NODE_WIDTH` × `VIEWPORT_NODE_HEIGHT` cell) — wider / shorter to reduce
 * empty vertical space; layout grid & edges still use RF dimensions.
 */
export const SIGMA_HTML_CARD_WIDTH = 248;
export const SIGMA_HTML_CARD_HEIGHT = 100;
