"""Post-process BOT050 Policy Graph scenes through the public API.

The script is intentionally API-first so it can run while the FastAPI
process owns the DuckDB write lock. It performs conservative, reversible
metadata edits:

* classifies policy-tool-like nodes as ``node_kind=instrument``;
* annotates relations and issues with matched policy-tool labels.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from typing import Any

import httpx

from bot050.scripts.issue_quality import (
    IssueQualityProfile,
    profile_by_name,
    review_scene_issue_quality,
)

EntityDict = dict[str, Any]
RelationDict = dict[str, Any]
IssueDict = dict[str, Any]

NONE_POLICY_TOOL = "无"
POSTPROCESS_CHILD_IDS_BY_SCENE = "postprocess_child_ids_by_scene"

_POLICY_TOOL_KEYWORDS = (
    "通知",
    "指南",
    "方案",
    "机制",
    "制度",
    "目录",
    "清单",
    "集采",
    "限价",
    "调控目标",
    "支付标准",
    "支付方式改革",
    "收费项目",
    "价格项目",
    "飞行检查",
    "竞价挂网",
    "保修期限",
    "知情同意",
    "政策",
    "专项治理",
    "定价模式",
    "分档定价",
    "价格调控",
    "备案",
    "异常警示",
    "结余留用",
)

_POLICY_TOOL_EXCLUSIONS = (
    "研究中心",
    "研究院",
    "工作组",
    "学院",
    "大学",
    "协会",
    "学会",
)

_POLICY_TOOL_DERIVED_TERMS = (
    ("集中带量采购", ("集采", "带量采购", "中选", "报量", "协议量")),
    ("配送考核", ("配送考核", "配送", "中选产品")),
    ("统一配送价", ("统一配送价", "配送价", "配送")),
    ("配送", ("配送",)),
    ("保修", ("保修",)),
    ("耗技分离", ("耗技分离", "技耗分离", "服务费", "材料费", "零差率")),
    ("技耗分离", ("耗技分离", "技耗分离", "服务费", "材料费", "零差率")),
    ("零差率", ("零差率",)),
    ("竞价挂网", ("竞价挂网", "挂网")),
    ("立项指南", ("立项指南", "立项", "价格项目")),
    ("价格项目", ("价格项目", "收费项目")),
    ("调控目标", ("调控目标", "价格调控")),
    ("价格调控", ("价格调控",)),
    ("飞行检查", ("飞检", "飞行检查")),
    ("医用耗材目录", ("医用耗材目录", "耗材目录", "医保编码", "国家编码")),
    ("耗材目录", ("医用耗材目录", "耗材目录", "医保编码", "国家编码")),
    ("支付标准", ("支付标准",)),
    ("专项治理", ("专项治理",)),
    ("知情同意", ("知情同意",)),
    ("质量年", ("质量年",)),
    ("备案", ("备案",)),
    ("异常警示", ("异常警示", "警示")),
    ("负面清单", ("负面清单",)),
    ("结余留用", ("结余留用",)),
    ("分档定价", ("分档定价",)),
)


@dataclass
class PostprocessPlan:
    entity_creates: list[dict[str, Any]] = field(default_factory=list)
    entity_updates: list[dict[str, Any]] = field(default_factory=list)
    relation_updates: list[dict[str, Any]] = field(default_factory=list)
    issue_updates: list[dict[str, Any]] = field(default_factory=list)
    issue_solution_count: int = 0

    @property
    def change_count(self) -> int:
        return (
            len(self.entity_creates)
            + len(self.entity_updates)
            + len(self.relation_updates)
            + len(self.issue_updates)
        )


def is_policy_tool_like(entity: EntityDict) -> bool:
    if entity.get("node_kind") == "instrument":
        return True
    if entity.get("actor_type") == "instrument":
        return True
    attributes = entity.get("attributes") or {}
    if isinstance(attributes, dict) and attributes.get("policy_tool") is True:
        return True
    label = str(entity.get("label") or "")
    if any(token in label for token in _POLICY_TOOL_EXCLUSIONS):
        return False
    return any(token in label for token in _POLICY_TOOL_KEYWORDS)


def build_postprocess_plan(
    *,
    scene_id: str,
    scene_entities: list[EntityDict],
    global_entities: list[EntityDict],
    relations: list[RelationDict],
    issues: list[IssueDict],
    scene_reference_ids: set[str] | None = None,
    quality_profile: IssueQualityProfile | None = None,
) -> PostprocessPlan:
    plan = PostprocessPlan()
    if scene_reference_ids:
        scene_entities = _scene_entities_with_cited_globals(
            scene_entities,
            global_entities,
            scene_reference_ids,
        )
    scene_entity_by_id = {str(entity["id"]): entity for entity in scene_entities}
    relation_by_id = {str(relation["id"]): relation for relation in relations}
    policy_tool_entities = [entity for entity in scene_entities if is_policy_tool_like(entity)]

    for entity in scene_entities:
        if is_policy_tool_like(entity):
            patch: dict[str, Any] = {"id": entity["id"]}
            if entity.get("node_kind") != "instrument":
                patch["node_kind"] = "instrument"
                patch["actor_type"] = "other"
            attributes = _merged_attributes(entity, {"policy_tool": True})
            if attributes != (entity.get("attributes") or {}):
                patch["attributes"] = attributes
            if len(patch) > 1:
                plan.entity_updates.append(patch)

    for relation in relations:
        tool_labels = _policy_tools_for_relation(
            relation,
            scene_entity_by_id,
            policy_tool_entities,
        )
        if not tool_labels:
            continue
        attributes = _merged_attributes(relation, {"policy_tools": tool_labels})
        if attributes != (relation.get("attributes") or {}):
            plan.relation_updates.append({"id": relation["id"], "attributes": attributes})

    quality_by_issue = {}
    if quality_profile is not None:
        quality_by_issue = {
            report.issue_id: report
            for report in review_scene_issue_quality(issues, profile=quality_profile)
        }

    for issue in issues:
        tool_labels, source = _policy_tools_for_issue(
            issue,
            relation_by_id,
            scene_entity_by_id,
            policy_tool_entities,
        )
        patch_attributes = {
            "policy_tools": tool_labels or [NONE_POLICY_TOOL],
            "policy_tool_match_source": source,
        }
        quality_report = quality_by_issue.get(str(issue.get("id") or ""))
        if quality_report is not None:
            patch_attributes.update(quality_report.as_attributes())
        attributes = _merged_attributes(issue, patch_attributes)
        if attributes != (issue.get("attributes") or {}):
            plan.issue_updates.append({"id": issue["id"], "attributes": attributes})
        plan.issue_solution_count += len(issue.get("solutions") or [])

    return plan

def _policy_tools_for_relation(
    relation: RelationDict,
    entity_by_id: dict[str, EntityDict],
    policy_tool_entities: list[EntityDict],
) -> list[str]:
    labels = _policy_tools_from_attributes(relation)
    labels.extend(
        _policy_tools_for_relation_content(
            relation,
            entity_by_id,
            policy_tool_entities,
        )
    )
    return _stable_union([], labels)


def _policy_tools_for_relation_content(
    relation: RelationDict,
    entity_by_id: dict[str, EntityDict],
    policy_tool_entities: list[EntityDict],
) -> list[str]:
    labels: list[str] = []
    for endpoint in (relation.get("src_id"), relation.get("dst_id")):
        entity = entity_by_id.get(str(endpoint))
        if entity is not None and is_policy_tool_like(entity):
            labels.append(str(entity.get("label")))
    labels.extend(
        _policy_tools_from_text(
            _row_text(relation, ("label", "description", "description_short")),
            policy_tool_entities,
        )
    )
    return _stable_union([], labels)


def _policy_tools_for_issue(
    issue: IssueDict,
    relation_by_id: dict[str, RelationDict],
    entity_by_id: dict[str, EntityDict],
    policy_tool_entities: list[EntityDict],
) -> tuple[list[str], str]:
    relation_attribute_tools: list[str] = []
    relation_content_tools: list[str] = []
    for relation_id in issue.get("anchored_relation_ids") or []:
        relation = relation_by_id.get(str(relation_id))
        if relation is not None:
            relation_attribute_tools.extend(_policy_tools_from_attributes(relation))
            relation_content_tools.extend(
                _policy_tools_for_relation_content(
                    relation,
                    entity_by_id,
                    policy_tool_entities,
                )
            )

    entity_tools: list[str] = []
    for entity_id in issue.get("anchored_entity_ids") or []:
        entity = entity_by_id.get(str(entity_id))
        if entity is not None and is_policy_tool_like(entity):
            entity_tools.append(str(entity.get("label")))

    text_tools = _policy_tools_from_issue_text(issue, policy_tool_entities)
    tool_labels = _stable_union(
        relation_attribute_tools,
        _stable_union(
            relation_content_tools,
            _stable_union(entity_tools, text_tools),
        ),
    )
    if tool_labels:
        if relation_content_tools:
            return tool_labels, "anchored_relation"
        if entity_tools:
            return tool_labels, "anchored_entity"
        if text_tools:
            return tool_labels, "issue_text"
        return tool_labels, "anchored_relation_attribute"

    return [], "unmatched"


def _policy_tools_from_attributes(row: dict[str, Any]) -> list[str]:
    attributes = row.get("attributes") or {}
    if not isinstance(attributes, dict):
        return []
    value = attributes.get("policy_tools")
    if not isinstance(value, list):
        return []
    return _stable_union([], [str(item) for item in value if str(item) != NONE_POLICY_TOOL])


def _policy_tools_from_issue_text(
    issue: IssueDict,
    policy_tool_entities: list[EntityDict],
) -> list[str]:
    haystack = _issue_text(issue)
    if not haystack:
        return []
    return _policy_tools_from_text(haystack, policy_tool_entities)


def _policy_tools_from_text(
    haystack: str,
    policy_tool_entities: list[EntityDict],
) -> list[str]:
    labels: list[str] = []
    for entity in policy_tool_entities:
        label = str(entity.get("label") or "")
        if not label:
            continue
        if any(term and term in haystack for term in _policy_tool_match_terms(entity)):
            labels.append(label)
    return _stable_union([], labels)


def _issue_text(issue: IssueDict) -> str:
    parts = [_row_text(issue, ("label", "description", "resolution_notes"))]
    for solution in issue.get("solutions") or []:
        if not isinstance(solution, dict):
            continue
        parts.append(
            _row_text(
                solution,
                (
                    "label",
                    "title",
                    "description",
                    "resolution_notes",
                    "implementation_path",
                    "expected_outcome",
                ),
            )
        )
    return "\n".join(part for part in parts if part)


def _row_text(row: dict[str, Any], keys: tuple[str, ...]) -> str:
    return "\n".join(str(row.get(key) or "") for key in keys)


def _policy_tool_match_terms(entity: EntityDict) -> list[str]:
    label = str(entity.get("label") or "")
    terms = [label]
    for separator in ("(", "（"):
        if separator in label:
            terms.append(label.split(separator, 1)[0])
    aliases = entity.get("aliases") or []
    if isinstance(aliases, list):
        terms.extend(str(alias) for alias in aliases)
    for label_token, derived_terms in _POLICY_TOOL_DERIVED_TERMS:
        if label_token in label:
            terms.extend(derived_terms)
    return _stable_union([], [term.strip() for term in terms if term and len(term.strip()) >= 2])


def _scene_entities_with_cited_globals(
    scene_entities: list[EntityDict],
    global_entities: list[EntityDict],
    scene_reference_ids: set[str],
) -> list[EntityDict]:
    current_ids = {str(entity.get("id")) for entity in scene_entities}
    out = [*scene_entities]
    for entity in global_entities:
        entity_id = str(entity.get("id"))
        if entity_id in current_ids:
            continue
        if _entity_cites_any_reference(entity, scene_reference_ids):
            out.append(entity)
            current_ids.add(entity_id)
    return out


def _entity_cites_any_reference(entity: EntityDict, scene_reference_ids: set[str]) -> bool:
    for citation in entity.get("citations") or []:
        if not isinstance(citation, dict):
            continue
        doc_id = citation.get("doc_id")
        if doc_id is not None and str(doc_id) in scene_reference_ids:
            return True
    return False


def _merged_attributes(
    row: dict[str, Any],
    patch: dict[str, Any],
    *,
    scene_id: str | None = None,
) -> dict[str, Any]:
    attributes = dict(row.get("attributes") or {})
    existing_scene_ids = [str(item) for item in attributes.get("postprocess_scene_ids", [])]
    patch_scene_ids = [str(item) for item in patch.get("postprocess_scene_ids", [])]
    existing_child_ids_by_scene = _child_ids_by_scene(attributes.get(POSTPROCESS_CHILD_IDS_BY_SCENE))
    patch_has_child_ids_by_scene = POSTPROCESS_CHILD_IDS_BY_SCENE in patch
    patch_child_ids_by_scene = _child_ids_by_scene(patch.get(POSTPROCESS_CHILD_IDS_BY_SCENE))
    attributes.update(
        {
            key: value
            for key, value in patch.items()
            if key not in {"postprocess_scene_ids", POSTPROCESS_CHILD_IDS_BY_SCENE}
        }
    )
    if scene_id is not None or patch_scene_ids:
        additions = patch_scene_ids + ([scene_id] if scene_id is not None else [])
        attributes["postprocess_scene_ids"] = _stable_union(
            existing_scene_ids,
            additions,
        )
    if patch_has_child_ids_by_scene:
        attributes[POSTPROCESS_CHILD_IDS_BY_SCENE] = {
            **existing_child_ids_by_scene,
            **patch_child_ids_by_scene,
        }
    return attributes


def _child_ids_by_scene(value: object) -> dict[str, list[str]]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, list[str]] = {}
    for scene_id, child_ids in value.items():
        if not isinstance(child_ids, list):
            continue
        out[str(scene_id)] = _stable_union([], [str(child_id) for child_id in child_ids])
    return out


def _same_string_set(first: list[str], second: object) -> bool:
    if not isinstance(second, list):
        return False
    return {str(item) for item in first} == {str(item) for item in second}


def _attributes_equivalent(first: dict[str, Any], second: dict[str, Any]) -> bool:
    return _normalized_attributes_for_compare(first) == _normalized_attributes_for_compare(second)


def _normalized_attributes_for_compare(attributes: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(attributes)
    if isinstance(normalized.get("postprocess_scene_ids"), list):
        normalized["postprocess_scene_ids"] = sorted(
            str(item) for item in normalized["postprocess_scene_ids"]
        )
    child_ids_by_scene = _child_ids_by_scene(normalized.get(POSTPROCESS_CHILD_IDS_BY_SCENE))
    if child_ids_by_scene:
        normalized[POSTPROCESS_CHILD_IDS_BY_SCENE] = {
            scene_id: sorted(child_ids) for scene_id, child_ids in child_ids_by_scene.items()
        }
    return normalized


def _stable_union(first: list[str], second: list[str]) -> list[str]:
    return list(dict.fromkeys([*first, *second]))


class Bot050Api:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(timeout=20, trust_env=False)

    def close(self) -> None:
        self.client.close()

    def list_scenes(self) -> list[dict[str, Any]]:
        return self._get_items("/api/scenes")

    def list_entities(self, scene_id: str | None = None) -> list[EntityDict]:
        path = "/api/entities" if scene_id is None else f"/api/entities?scene_id={scene_id}"
        return self._get_items(path)

    def list_relations(self, scene_id: str) -> list[RelationDict]:
        return self._get_items(f"/api/relations?scene_id={scene_id}")

    def list_issues(self, scene_id: str) -> list[IssueDict]:
        return self._get_items(f"/api/issues?scene_id={scene_id}")

    def list_scene_reference_ids(self, scene_id: str) -> set[str]:
        reference_ids = {
            str(item["id"])
            for item in self._get_items(f"/api/documents?scene_id={scene_id}")
            if item.get("id") is not None
        }
        attachments_response = self.client.get(
            f"{self.base_url}/api/scenes/{scene_id}/attachments"
        )
        attachments_response.raise_for_status()
        reference_ids.update(
            str(item["id"])
            for item in attachments_response.json().get("items", [])
            if item.get("id") is not None
        )
        return reference_ids

    def create_entity(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = self.client.post(f"{self.base_url}/api/entities", json=payload)
        response.raise_for_status()
        return response.json()

    def update_entity(self, entity_id: str, payload: dict[str, Any]) -> None:
        self._patch(f"/api/entities/{entity_id}", payload)

    def update_relation(self, relation_id: str, payload: dict[str, Any]) -> None:
        self._patch(f"/api/relations/{relation_id}", payload)

    def update_issue(self, issue_id: str, payload: dict[str, Any]) -> None:
        self._patch(f"/api/issues/{issue_id}", payload)

    def _get_items(self, path: str) -> list[dict[str, Any]]:
        response = self.client.get(f"{self.base_url}{path}")
        response.raise_for_status()
        return response.json()["items"]

    def _patch(self, path: str, payload: dict[str, Any]) -> None:
        response = self.client.patch(f"{self.base_url}{path}", json=payload)
        response.raise_for_status()


def apply_plan(api: Bot050Api, plan: PostprocessPlan) -> None:
    for payload in plan.entity_creates:
        api.create_entity(payload)
    for patch in plan.entity_updates:
        entity_id = str(patch["id"])
        api.update_entity(entity_id, _without_id(patch))
    for patch in plan.relation_updates:
        relation_id = str(patch["id"])
        api.update_relation(relation_id, _without_id(patch))
    for patch in plan.issue_updates:
        issue_id = str(patch["id"])
        api.update_issue(issue_id, _without_id(patch))


def _without_id(row: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if key != "id"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Post-process BOT050 Policy Graph scenes.")
    parser.add_argument("--api-base", default="http://127.0.0.1:8050")
    parser.add_argument("--scene-id", action="append", default=[])
    parser.add_argument(
        "--quality-profile",
        default=None,
        help="Optional issue quality profile, e.g. drug_payment_standard.",
    )
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    quality_profile = profile_by_name(args.quality_profile)

    api = Bot050Api(args.api_base)
    try:
        scenes = api.list_scenes()
        target_scene_ids = set(args.scene_id) if args.scene_id else {scene["id"] for scene in scenes}
        global_entities = api.list_entities()
        total = PostprocessPlan()
        for scene in scenes:
            scene_id = str(scene["id"])
            if scene_id not in target_scene_ids:
                continue
            plan = build_postprocess_plan(
                scene_id=scene_id,
                scene_entities=api.list_entities(scene_id),
                global_entities=global_entities,
                relations=api.list_relations(scene_id),
                issues=api.list_issues(scene_id),
                scene_reference_ids=api.list_scene_reference_ids(scene_id),
                quality_profile=quality_profile,
            )
            print(
                f"{scene.get('name', scene_id)}: "
                f"creates={len(plan.entity_creates)} entity_updates={len(plan.entity_updates)} "
                f"relation_updates={len(plan.relation_updates)} issue_updates={len(plan.issue_updates)} "
                f"solutions_seen={plan.issue_solution_count}"
            )
            if args.apply:
                apply_plan(api, plan)
                if plan.entity_creates or plan.entity_updates:
                    global_entities = api.list_entities()
            total.entity_creates.extend(plan.entity_creates)
            total.entity_updates.extend(plan.entity_updates)
            total.relation_updates.extend(plan.relation_updates)
            total.issue_updates.extend(plan.issue_updates)
            total.issue_solution_count += plan.issue_solution_count
        mode = "applied" if args.apply else "dry-run"
        print(
            f"{mode}: changes={total.change_count} "
            f"creates={len(total.entity_creates)} entity_updates={len(total.entity_updates)} "
            f"relation_updates={len(total.relation_updates)} issue_updates={len(total.issue_updates)} "
            f"solutions_seen={total.issue_solution_count}"
        )
        return 0
    finally:
        api.close()


if __name__ == "__main__":
    raise SystemExit(main())
