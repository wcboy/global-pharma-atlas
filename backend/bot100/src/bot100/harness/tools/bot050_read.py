"""Read-only BOT050 Policy Graph bridge tools for BOT100.

These tools call BOT050's public HTTP API through GET-only requests. They are
registered in BOT100 so chat tool_use and BOT100's MCP server can inspect
Policy Graph scenes without exposing any write, patch, delete, ingest, upload,
or draft mutation capability.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool
from .config import ToolConfig

DEFAULT_BOT050_BASE_URL = "http://127.0.0.1:8050"
DEFAULT_MAX_ITEMS = 200
DEFAULT_MAX_CHARS = 30000
MAX_ITEMS_HARD_LIMIT = 1000
MAX_CHARS_HARD_LIMIT = 120000

_SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


class Bot050HttpClient:
    """Small GET-only HTTP client for BOT050 JSON endpoints."""

    def __init__(self, base_url: str | None = None, timeout: float = 20.0) -> None:
        self.base_url = (base_url or os.getenv("BOT050_BASE_URL") or DEFAULT_BOT050_BASE_URL).rstrip("/")
        self.timeout = timeout

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if not path.startswith("/"):
            path = f"/{path}"
        clean_params = {
            key: value
            for key, value in (params or {}).items()
            if value is not None
        }
        query = f"?{urlencode(clean_params, doseq=True)}" if clean_params else ""
        url = f"{self.base_url}{path}{query}"
        headers = {"Accept": "application/json"}
        token = os.getenv("BOT050_API_TOKEN", "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = Request(url, headers=headers, method="GET")
        try:
            with urlopen(request, timeout=self.timeout) as response:  # noqa: S310 - local/dev API bridge
                raw = response.read().decode("utf-8")
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"BOT050 GET {path} failed: HTTP {exc.code} {body[:500]}") from exc
        except URLError as exc:
            raise RuntimeError(f"BOT050 GET {path} failed: {exc.reason}") from exc
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"BOT050 GET {path} returned non-JSON response") from exc


def _as_items(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return [item for item in data["items"] if isinstance(item, dict)]
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    return []


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _count_list(value: Any) -> int:
    return len(value) if isinstance(value, list) else 0


def _safe_int(
    payload: dict[str, Any],
    key: str,
    *,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    try:
        value = int(payload.get(key, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _safe_bool(payload: dict[str, Any], key: str, *, default: bool) -> bool:
    value = payload.get(key, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    return bool(value)


def _required_scene_id(payload: dict[str, Any]) -> str | None:
    scene_id = payload.get("scene_id")
    if not isinstance(scene_id, str) or not scene_id.strip():
        return None
    return scene_id.strip()


def _limit(items: list[dict[str, Any]], max_items: int) -> tuple[list[dict[str, Any]], bool]:
    return items[:max_items], len(items) > max_items


def _graph_export_path(scene_id: str) -> str:
    return f"/api/scenes/{quote(scene_id, safe='')}/export"


def _label_lookup(entities: list[dict[str, Any]]) -> dict[str, str]:
    return {
        str(entity.get("id")): str(entity.get("label"))
        for entity in entities
        if entity.get("id") is not None and entity.get("label") is not None
    }


def _relation_lookup(relations: list[dict[str, Any]]) -> dict[str, str]:
    return {
        str(relation.get("id")): str(relation.get("label"))
        for relation in relations
        if relation.get("id") is not None and relation.get("label") is not None
    }


def _entity_summary(
    entity: dict[str, Any],
    *,
    include_source_refs: bool,
    include_citations: bool,
    detail: bool = False,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": entity.get("id"),
        "label": entity.get("label"),
        "node_kind": entity.get("node_kind"),
        "actor_type": entity.get("actor_type"),
        "secondary_actor_types": _as_list(entity.get("secondary_actor_types")),
        "description_short": entity.get("description_short"),
        "aliases": _as_list(entity.get("aliases")),
        "tags": _as_list(entity.get("tags")),
        "sub_entity_ids": _as_list(entity.get("sub_entity_ids")),
        "source_ref_count": _count_list(entity.get("source_refs")),
        "citation_count": _count_list(entity.get("citations")),
    }
    if include_source_refs or detail:
        out["source_refs"] = _as_list(entity.get("source_refs"))
    if include_citations or detail:
        out["citations"] = _as_list(entity.get("citations"))
    if detail:
        out["attributes"] = _as_dict(entity.get("attributes"))
        out["extra"] = _as_dict(entity.get("extra"))
        out["created_via"] = entity.get("created_via")
        out["schema_version"] = entity.get("schema_version")
        out["created_at"] = entity.get("created_at")
        out["updated_at"] = entity.get("updated_at")
    return out


def _relation_summary(
    relation: dict[str, Any],
    labels: dict[str, str],
    *,
    include_source_refs: bool,
    include_citations: bool,
    detail: bool = False,
) -> dict[str, Any]:
    src_id = relation.get("src_id")
    dst_id = relation.get("dst_id")
    out: dict[str, Any] = {
        "id": relation.get("id"),
        "label": relation.get("label"),
        "interaction_type": relation.get("interaction_type"),
        "direction": relation.get("direction"),
        "src_id": src_id,
        "src_label": labels.get(str(src_id), "(unknown)"),
        "dst_id": dst_id,
        "dst_label": labels.get(str(dst_id), "(unknown)"),
        "description_short": relation.get("description_short"),
        "tags": _as_list(relation.get("tags")),
        "source_ref_count": _count_list(relation.get("source_refs")),
        "citation_count": _count_list(relation.get("citations")),
    }
    if include_source_refs or detail:
        out["source_refs"] = _as_list(relation.get("source_refs"))
    if include_citations or detail:
        out["citations"] = _as_list(relation.get("citations"))
    if detail:
        out["scene_ids"] = _as_list(relation.get("scene_ids"))
        out["attributes"] = _as_dict(relation.get("attributes"))
        out["extra"] = _as_dict(relation.get("extra"))
        out["created_via"] = relation.get("created_via")
        out["schema_version"] = relation.get("schema_version")
        out["created_at"] = relation.get("created_at")
        out["updated_at"] = relation.get("updated_at")
    return out


def _group_summary(
    group: dict[str, Any],
    labels: dict[str, str],
    *,
    include_source_refs: bool,
    include_citations: bool,
    detail: bool = False,
) -> dict[str, Any]:
    member_ids = [str(member_id) for member_id in _as_list(group.get("member_node_ids"))]
    out: dict[str, Any] = {
        "id": group.get("id"),
        "label": group.get("label"),
        "semantic_type": group.get("semantic_type"),
        "description": group.get("description"),
        "member_node_ids": member_ids,
        "member_labels": [labels.get(member_id, "(unknown)") for member_id in member_ids],
        "source_ref_count": _count_list(group.get("source_refs")),
        "citation_count": _count_list(group.get("citations")),
    }
    if include_source_refs or detail:
        out["source_refs"] = _as_list(group.get("source_refs"))
    if include_citations or detail:
        out["citations"] = _as_list(group.get("citations"))
    if detail:
        out["scene_ids"] = _as_list(group.get("scene_ids"))
        out["attributes"] = _as_dict(group.get("attributes"))
        out["extra"] = _as_dict(group.get("extra"))
        out["created_via"] = group.get("created_via")
        out["schema_version"] = group.get("schema_version")
        out["created_at"] = group.get("created_at")
        out["updated_at"] = group.get("updated_at")
    return out


def _solution_summary(solution: dict[str, Any], *, detail: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": solution.get("id"),
        "issue_id": solution.get("issue_id"),
        "label": solution.get("label"),
        "description": solution.get("description"),
        "status": solution.get("status"),
        "source_doc_ids": _as_list(solution.get("source_doc_ids")),
        "source_ref_count": _count_list(solution.get("source_refs")),
        "citation_count": _count_list(solution.get("citations")),
    }
    if detail:
        out["source_refs"] = _as_list(solution.get("source_refs"))
        out["citations"] = _as_list(solution.get("citations"))
        out["attributes"] = _as_dict(solution.get("attributes"))
        out["tags"] = _as_list(solution.get("tags"))
        out["extra"] = _as_dict(solution.get("extra"))
        out["created_via"] = solution.get("created_via")
    return out


def _issue_summary(
    issue: dict[str, Any],
    labels: dict[str, str],
    relation_labels: dict[str, str],
    *,
    detail: bool = False,
) -> dict[str, Any]:
    entity_ids = [str(entity_id) for entity_id in _as_list(issue.get("anchored_entity_ids"))]
    relation_ids = [str(relation_id) for relation_id in _as_list(issue.get("anchored_relation_ids"))]
    out: dict[str, Any] = {
        "id": issue.get("id"),
        "scene_id": issue.get("scene_id"),
        "label": issue.get("label"),
        "severity": issue.get("severity"),
        "status": issue.get("status"),
        "description": issue.get("description"),
        "anchored_entity_ids": entity_ids,
        "anchored_relation_ids": relation_ids,
        "anchor_labels": {
            "entities": [labels.get(entity_id, "(unknown)") for entity_id in entity_ids],
            "relations": [relation_labels.get(relation_id, "(unknown)") for relation_id in relation_ids],
        },
        "source_doc_ids": _as_list(issue.get("source_doc_ids")),
        "resolution_notes": issue.get("resolution_notes"),
        "source_ref_count": _count_list(issue.get("source_refs")),
        "citation_count": _count_list(issue.get("citations")),
        "solutions": [
            _solution_summary(solution, detail=detail)
            for solution in _as_list(issue.get("solutions"))
            if isinstance(solution, dict)
        ],
    }
    if detail:
        out["source_refs"] = _as_list(issue.get("source_refs"))
        out["citations"] = _as_list(issue.get("citations"))
        out["attributes"] = _as_dict(issue.get("attributes"))
        out["tags"] = _as_list(issue.get("tags"))
        out["extra"] = _as_dict(issue.get("extra"))
        out["created_via"] = issue.get("created_via")
    return out


def _distribution(items: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        value = item.get(key) or "(unknown)"
        counts[str(value)] = counts.get(str(value), 0) + 1
    return counts


def _graph_counts(graph: dict[str, Any]) -> dict[str, int]:
    return {
        "entities": _count_list(graph.get("entities")),
        "relations": _count_list(graph.get("relations")),
        "groups": _count_list(graph.get("groups")),
    }


def _mark_max_chars(output: dict[str, Any], max_chars: int) -> dict[str, Any]:
    """Reduce large collection payloads until the JSON output fits roughly."""
    text = json.dumps(output, ensure_ascii=False)
    if len(text) <= max_chars:
        if isinstance(output.get("truncated"), dict):
            output["truncated"]["by_max_chars"] = False
        output["estimated_json_chars"] = len(text)
        return output

    if isinstance(output.get("truncated"), dict):
        output["truncated"]["by_max_chars"] = True

    for _ in range(12):
        text = json.dumps(output, ensure_ascii=False)
        if len(text) <= max_chars:
            break
        largest_key = ""
        largest_len = 0
        for key in ("scenes", "entities", "relations", "groups", "issues"):
            value = output.get(key)
            if isinstance(value, list) and len(value) > largest_len:
                largest_key = key
                largest_len = len(value)
        if not largest_key:
            break
        keep = max(0, largest_len // 2)
        output[largest_key] = output[largest_key][:keep]
    output["estimated_json_chars"] = len(json.dumps(output, ensure_ascii=False))
    return output


class _Bot050ReadTool(BaseTool):
    input_schema: dict[str, Any] = {}

    def __init__(self, config: ToolConfig, client: Any | None = None) -> None:
        self.config = config
        self.client = client or Bot050HttpClient()

    def _success(self, output: dict[str, Any], start: float) -> ToolExecutionResult:
        return ToolExecutionResult(
            tool_name=self.name,
            status="success",
            output=output,
            duration_ms=int((time.time() - start) * 1000),
        )

    def _failed(self, error: str, start: float) -> ToolExecutionResult:
        return ToolExecutionResult(
            tool_name=self.name,
            status="failed",
            error=error,
            duration_ms=int((time.time() - start) * 1000),
        )

    def _load_graph(self, scene_id: str) -> dict[str, Any]:
        data = self.client.get(_graph_export_path(scene_id), {"format": "json"})
        if not isinstance(data, dict):
            raise RuntimeError("BOT050 scene export returned non-object JSON")
        data.setdefault("entities", [])
        data.setdefault("relations", [])
        data.setdefault("groups", [])
        return data

    def _load_issues(self, scene_id: str) -> list[dict[str, Any]]:
        return _as_items(self.client.get("/api/issues", {"scene_id": scene_id}))


class Bot050ListScenesTool(_Bot050ReadTool):
    name = "bot050_list_scenes"
    description = "Read BOT050 Policy Graph scenes and their entity/relation counts. GET-only."
    input_schema = {
        "limit": {"type": "integer", "description": "Maximum scenes to return. Default: 100."},
        "max_chars": {"type": "integer", "description": "Approximate maximum JSON chars. Default: 30000."},
    }

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        start = time.time()
        try:
            limit = _safe_int(payload, "limit", default=100, minimum=1, maximum=MAX_ITEMS_HARD_LIMIT)
            max_chars = _safe_int(
                payload,
                "max_chars",
                default=DEFAULT_MAX_CHARS,
                minimum=2000,
                maximum=MAX_CHARS_HARD_LIMIT,
            )
            items = _as_items(self.client.get("/api/scenes"))
            limited, truncated = _limit(items, limit)
            output = {
                "read_only": True,
                "bot050_base_url": getattr(self.client, "base_url", ""),
                "count": len(items),
                "scenes": limited,
                "truncated": {"scenes": truncated, "by_max_chars": False},
            }
            return self._success(_mark_max_chars(output, max_chars), start)
        except Exception as exc:  # noqa: BLE001 - tool boundary returns structured failure
            return self._failed(str(exc), start)


class Bot050GetSceneGraphTool(_Bot050ReadTool):
    name = "bot050_get_scene_graph"
    description = (
        "Read one BOT050 scene graph via /api/scenes/{scene_id}/export?format=json. "
        "Returns scene, entities, relations, groups, labels, citations/source refs, and counts."
    )
    input_schema = {
        "scene_id": {"type": "string", "required": True},
        "max_items": {"type": "integer", "description": "Maximum entities/relations/groups per collection. Default: 200."},
        "max_chars": {"type": "integer", "description": "Approximate maximum JSON chars. Default: 30000."},
        "include_source_refs": {"type": "boolean", "description": "Include raw source_refs arrays. Default: true."},
        "include_citations": {"type": "boolean", "description": "Include raw citation arrays. Default: true."},
    }

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        start = time.time()
        scene_id = _required_scene_id(payload)
        if not scene_id:
            return self._failed("Missing required param: scene_id", start)
        try:
            max_items = _safe_int(
                payload,
                "max_items",
                default=DEFAULT_MAX_ITEMS,
                minimum=1,
                maximum=MAX_ITEMS_HARD_LIMIT,
            )
            max_chars = _safe_int(
                payload,
                "max_chars",
                default=DEFAULT_MAX_CHARS,
                minimum=2000,
                maximum=MAX_CHARS_HARD_LIMIT,
            )
            include_source_refs = _safe_bool(payload, "include_source_refs", default=True)
            include_citations = _safe_bool(payload, "include_citations", default=True)
            graph = self._load_graph(scene_id)
            entities = _as_list(graph.get("entities"))
            relations = _as_list(graph.get("relations"))
            groups = _as_list(graph.get("groups"))
            labels = _label_lookup([e for e in entities if isinstance(e, dict)])
            limited_entities, entities_truncated = _limit(
                [
                    _entity_summary(
                        entity,
                        include_source_refs=include_source_refs,
                        include_citations=include_citations,
                    )
                    for entity in entities
                    if isinstance(entity, dict)
                ],
                max_items,
            )
            limited_relations, relations_truncated = _limit(
                [
                    _relation_summary(
                        relation,
                        labels,
                        include_source_refs=include_source_refs,
                        include_citations=include_citations,
                    )
                    for relation in relations
                    if isinstance(relation, dict)
                ],
                max_items,
            )
            limited_groups, groups_truncated = _limit(
                [
                    _group_summary(
                        group,
                        labels,
                        include_source_refs=include_source_refs,
                        include_citations=include_citations,
                    )
                    for group in groups
                    if isinstance(group, dict)
                ],
                max_items,
            )
            output = {
                "read_only": True,
                "scene_id": scene_id,
                "scene": graph.get("scene"),
                "counts": _graph_counts(graph),
                "entities": limited_entities,
                "relations": limited_relations,
                "groups": limited_groups,
                "truncated": {
                    "entities": entities_truncated,
                    "relations": relations_truncated,
                    "groups": groups_truncated,
                    "by_max_chars": False,
                },
            }
            return self._success(_mark_max_chars(output, max_chars), start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class Bot050FindEntitiesTool(_Bot050ReadTool):
    name = "bot050_find_entities"
    description = "Search BOT050 scene entities by label, aliases, description, actor_type, or tags. GET-only."
    input_schema = {
        "scene_id": {"type": "string", "required": True},
        "pattern": {"type": "string", "description": "Case-insensitive substring. Empty string returns all."},
        "limit": {"type": "integer", "description": "Maximum matches. Default: 20."},
    }

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        start = time.time()
        scene_id = _required_scene_id(payload)
        if not scene_id:
            return self._failed("Missing required param: scene_id", start)
        try:
            needle = str(payload.get("pattern") or "").lower()
            limit = _safe_int(payload, "limit", default=20, minimum=1, maximum=MAX_ITEMS_HARD_LIMIT)
            graph = self._load_graph(scene_id)
            matches: list[dict[str, Any]] = []
            for entity in _as_list(graph.get("entities")):
                if not isinstance(entity, dict):
                    continue
                haystack = " ".join(
                    str(part)
                    for part in (
                        entity.get("label", ""),
                        entity.get("actor_type", ""),
                        entity.get("description_short", ""),
                        " ".join(str(alias) for alias in _as_list(entity.get("aliases"))),
                        " ".join(str(tag) for tag in _as_list(entity.get("tags"))),
                    )
                ).lower()
                if needle and needle not in haystack:
                    continue
                matches.append(
                    _entity_summary(entity, include_source_refs=False, include_citations=False)
                )
            limited, truncated = _limit(matches, limit)
            return self._success(
                {
                    "read_only": True,
                    "scene_id": scene_id,
                    "pattern": needle,
                    "total_matches": len(matches),
                    "matches": limited,
                    "truncated": truncated,
                },
                start,
            )
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class Bot050InspectEntityTool(_Bot050ReadTool):
    name = "bot050_inspect_entity"
    description = "Read one BOT050 entity with incident scene relations and neighbor labels. GET-only."
    input_schema = {
        "scene_id": {"type": "string", "required": True},
        "entity_id": {"type": "string", "required": True},
    }

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        start = time.time()
        scene_id = _required_scene_id(payload)
        entity_id = payload.get("entity_id")
        if not scene_id:
            return self._failed("Missing required param: scene_id", start)
        if not isinstance(entity_id, str) or not entity_id.strip():
            return self._failed("Missing required param: entity_id", start)
        entity_id = entity_id.strip()
        try:
            graph = self._load_graph(scene_id)
            entities = [e for e in _as_list(graph.get("entities")) if isinstance(e, dict)]
            relations = [r for r in _as_list(graph.get("relations")) if isinstance(r, dict)]
            target = next((entity for entity in entities if entity.get("id") == entity_id), None)
            if target is None:
                return self._failed(f"entity {entity_id!r} not found in scene {scene_id!r}", start)
            labels = _label_lookup(entities)
            incident = []
            for relation in relations:
                if relation.get("src_id") != entity_id and relation.get("dst_id") != entity_id:
                    continue
                src_id = relation.get("src_id")
                dst_id = relation.get("dst_id")
                this_side = "src" if src_id == entity_id else "dst"
                other_id = dst_id if this_side == "src" else src_id
                item = _relation_summary(
                    relation,
                    labels,
                    include_source_refs=True,
                    include_citations=True,
                )
                item["this_side"] = this_side
                item["other_id"] = other_id
                item["other_label"] = labels.get(str(other_id), "(unknown)")
                incident.append(item)
            return self._success(
                {
                    "read_only": True,
                    "scene_id": scene_id,
                    "entity": _entity_summary(
                        target,
                        include_source_refs=True,
                        include_citations=True,
                        detail=True,
                    ),
                    "incident_relations": incident,
                },
                start,
            )
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class Bot050ListRelationsTool(_Bot050ReadTool):
    name = "bot050_list_relations"
    description = "List BOT050 scene relations with src/dst labels, optionally filtered by interaction_type. GET-only."
    input_schema = {
        "scene_id": {"type": "string", "required": True},
        "interaction_type": {"type": "string", "description": "Optional relation interaction_type filter."},
        "limit": {"type": "integer", "description": "Maximum relations. Default: 100."},
    }

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        start = time.time()
        scene_id = _required_scene_id(payload)
        if not scene_id:
            return self._failed("Missing required param: scene_id", start)
        try:
            graph = self._load_graph(scene_id)
            labels = _label_lookup([e for e in _as_list(graph.get("entities")) if isinstance(e, dict)])
            interaction_type = payload.get("interaction_type")
            relations = [
                relation
                for relation in _as_list(graph.get("relations"))
                if isinstance(relation, dict)
                and (
                    not interaction_type
                    or relation.get("interaction_type") == interaction_type
                )
            ]
            limit = _safe_int(payload, "limit", default=100, minimum=1, maximum=MAX_ITEMS_HARD_LIMIT)
            summaries, truncated = _limit(
                [
                    _relation_summary(
                        relation,
                        labels,
                        include_source_refs=False,
                        include_citations=False,
                    )
                    for relation in relations
                ],
                limit,
            )
            return self._success(
                {
                    "read_only": True,
                    "scene_id": scene_id,
                    "interaction_type": interaction_type,
                    "total": len(relations),
                    "returned": len(summaries),
                    "relations": summaries,
                    "truncated": truncated,
                },
                start,
            )
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class Bot050InspectRelationTool(_Bot050ReadTool):
    name = "bot050_inspect_relation"
    description = "Read one BOT050 relation with resolved src/dst entity labels. GET-only."
    input_schema = {
        "scene_id": {"type": "string", "required": True},
        "relation_id": {"type": "string", "required": True},
    }

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        start = time.time()
        scene_id = _required_scene_id(payload)
        relation_id = payload.get("relation_id")
        if not scene_id:
            return self._failed("Missing required param: scene_id", start)
        if not isinstance(relation_id, str) or not relation_id.strip():
            return self._failed("Missing required param: relation_id", start)
        relation_id = relation_id.strip()
        try:
            graph = self._load_graph(scene_id)
            labels = _label_lookup([e for e in _as_list(graph.get("entities")) if isinstance(e, dict)])
            relations = [r for r in _as_list(graph.get("relations")) if isinstance(r, dict)]
            target = next((relation for relation in relations if relation.get("id") == relation_id), None)
            if target is None:
                return self._failed(f"relation {relation_id!r} not found in scene {scene_id!r}", start)
            return self._success(
                {
                    "read_only": True,
                    "scene_id": scene_id,
                    "relation": _relation_summary(
                        target,
                        labels,
                        include_source_refs=True,
                        include_citations=True,
                        detail=True,
                    ),
                },
                start,
            )
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class Bot050ListIssuesTool(_Bot050ReadTool):
    name = "bot050_list_issues"
    description = "List BOT050 policy-implementation issues with solutions and resolved anchor labels. GET-only."
    input_schema = {
        "scene_id": {"type": "string", "required": True},
        "severity_min": {"type": "string", "description": "Optional minimum severity: critical, high, medium, low."},
        "limit": {"type": "integer", "description": "Maximum issues. Default: 100."},
    }

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        start = time.time()
        scene_id = _required_scene_id(payload)
        if not scene_id:
            return self._failed("Missing required param: scene_id", start)
        try:
            severity_min = payload.get("severity_min")
            if severity_min is not None:
                severity_min = str(severity_min).lower()
                if severity_min not in _SEVERITY_RANK:
                    return self._failed("severity_min must be one of: critical, high, medium, low", start)
            issues = self._load_issues(scene_id)
            graph = self._load_graph(scene_id)
            labels = _label_lookup([e for e in _as_list(graph.get("entities")) if isinstance(e, dict)])
            relation_labels = _relation_lookup(
                [r for r in _as_list(graph.get("relations")) if isinstance(r, dict)]
            )
            threshold = _SEVERITY_RANK.get(severity_min or "low", 3)
            filtered = [
                issue
                for issue in issues
                if _SEVERITY_RANK.get(str(issue.get("severity", "low")).lower(), 3) <= threshold
            ]
            limit = _safe_int(payload, "limit", default=100, minimum=1, maximum=MAX_ITEMS_HARD_LIMIT)
            summaries, truncated = _limit(
                [
                    _issue_summary(
                        issue,
                        labels,
                        relation_labels,
                        detail=True,
                    )
                    for issue in filtered
                ],
                limit,
            )
            return self._success(
                {
                    "read_only": True,
                    "scene_id": scene_id,
                    "severity_min": severity_min,
                    "total": len(filtered),
                    "returned": len(summaries),
                    "issues": summaries,
                    "truncated": truncated,
                },
                start,
            )
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class Bot050GetGraphSnapshotTool(_Bot050ReadTool):
    name = "bot050_get_graph_snapshot"
    description = (
        "Read a compact full BOT050 scene inventory: counts, distributions, "
        "entities, relations, groups, issues, and solutions. GET-only."
    )
    input_schema = {
        "scene_id": {"type": "string", "required": True},
        "max_items": {"type": "integer", "description": "Maximum items per collection. Default: 200."},
        "max_chars": {"type": "integer", "description": "Approximate maximum JSON chars. Default: 30000."},
    }

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        start = time.time()
        scene_id = _required_scene_id(payload)
        if not scene_id:
            return self._failed("Missing required param: scene_id", start)
        try:
            max_items = _safe_int(
                payload,
                "max_items",
                default=DEFAULT_MAX_ITEMS,
                minimum=1,
                maximum=MAX_ITEMS_HARD_LIMIT,
            )
            max_chars = _safe_int(
                payload,
                "max_chars",
                default=DEFAULT_MAX_CHARS,
                minimum=2000,
                maximum=MAX_CHARS_HARD_LIMIT,
            )
            graph = self._load_graph(scene_id)
            issues = self._load_issues(scene_id)
            entities = [e for e in _as_list(graph.get("entities")) if isinstance(e, dict)]
            relations = [r for r in _as_list(graph.get("relations")) if isinstance(r, dict)]
            groups = [g for g in _as_list(graph.get("groups")) if isinstance(g, dict)]
            labels = _label_lookup(entities)
            relation_labels = _relation_lookup(relations)
            issue_summaries = [
                _issue_summary(issue, labels, relation_labels, detail=False)
                for issue in issues
                if isinstance(issue, dict)
            ]
            solution_count = sum(len(_as_list(issue.get("solutions"))) for issue in issues)
            entity_summaries, entities_truncated = _limit(
                [
                    _entity_summary(entity, include_source_refs=False, include_citations=False)
                    for entity in entities
                ],
                max_items,
            )
            relation_summaries, relations_truncated = _limit(
                [
                    _relation_summary(
                        relation,
                        labels,
                        include_source_refs=False,
                        include_citations=False,
                    )
                    for relation in relations
                ],
                max_items,
            )
            group_summaries, groups_truncated = _limit(
                [
                    _group_summary(
                        group,
                        labels,
                        include_source_refs=False,
                        include_citations=False,
                    )
                    for group in groups
                ],
                max_items,
            )
            limited_issues, issues_truncated = _limit(issue_summaries, max_items)
            output = {
                "read_only": True,
                "scene_id": scene_id,
                "scene": graph.get("scene"),
                "counts": {
                    **_graph_counts(graph),
                    "issues": len(issues),
                    "solutions": solution_count,
                },
                "actor_type_distribution": _distribution(entities, "actor_type"),
                "interaction_type_distribution": _distribution(relations, "interaction_type"),
                "entity_labels": [entity.get("label") for entity in entities],
                "entities": entity_summaries,
                "relations": relation_summaries,
                "groups": group_summaries,
                "issues": limited_issues,
                "truncated": {
                    "entities": entities_truncated,
                    "relations": relations_truncated,
                    "groups": groups_truncated,
                    "issues": issues_truncated,
                    "by_max_chars": False,
                },
            }
            return self._success(_mark_max_chars(output, max_chars), start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


BOT050_READ_TOOL_CLASSES = [
    Bot050ListScenesTool,
    Bot050GetSceneGraphTool,
    Bot050FindEntitiesTool,
    Bot050InspectEntityTool,
    Bot050ListRelationsTool,
    Bot050InspectRelationTool,
    Bot050ListIssuesTool,
    Bot050GetGraphSnapshotTool,
]
