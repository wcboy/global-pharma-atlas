import type { Entity } from "./types";

export function isPolicyToolEntity(entity: Pick<Entity, "node_kind" | "actor_type" | "attributes">): boolean {
  return (
    entity.node_kind === "instrument" ||
    entity.actor_type === "instrument" ||
    entity.attributes?.policy_tool === true
  );
}
