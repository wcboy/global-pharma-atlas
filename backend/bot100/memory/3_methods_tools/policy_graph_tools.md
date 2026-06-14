# Policy Graph Tool Context

The `bot050_*` tools are GET-only BOT050 Policy Graph readers exposed through
BOT100.

## Read Boundary

- No create, patch, delete, upload, ingest, draft, or attachment download tool is
  registered in BOT100.
- Scene graph reads come from `/api/scenes/{scene_id}/export?format=json`.
- Issue reads include issues, solutions, anchors, and resolved labels where the
  exported graph provides them.

## Tool Order

1. `bot050_list_scenes` to identify the target scene.
2. `bot050_get_graph_snapshot` for a compact overview.
3. `bot050_find_entities` / `bot050_list_relations` for narrowing.
4. `bot050_inspect_entity` / `bot050_inspect_relation` for details.
5. `bot050_list_issues` for policy implementation issues and solutions.
