import { LAYOUT_NODE_WIDTH, VIEWPORT_NODE_HEIGHT } from "./layout";

/** React Flow / seed positions are top-left of the policy node card. */
export function nodeGraphCenterFromTopLeft(pos: { x: number; y: number }): { x: number; y: number } {
  return {
    x: pos.x + LAYOUT_NODE_WIDTH / 2,
    y: pos.y + VIEWPORT_NODE_HEIGHT / 2,
  };
}

export function topLeftFromNodeGraphCenter(c: { x: number; y: number }): { x: number; y: number } {
  return {
    x: c.x - LAYOUT_NODE_WIDTH / 2,
    y: c.y - VIEWPORT_NODE_HEIGHT / 2,
  };
}
