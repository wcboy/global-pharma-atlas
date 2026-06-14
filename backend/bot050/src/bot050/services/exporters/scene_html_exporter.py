"""Interactive HTML scene snapshot exporter.

The output is intentionally self-contained: no external CSS, no external JS,
and no API calls. It is meant to be sent to policy experts as a frozen scene
snapshot with enough interaction to inspect entities, relations, groups,
issues, solutions, and source provenance without exposing edit/save surfaces.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html import escape
from typing import TYPE_CHECKING, Literal

from bot050.api.errors import NotFoundError
from bot050.persistence.repositories.attachments import AttachmentsRepo
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.documents import DocumentsRepo
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.repositories.solutions import SolutionsRepo
from bot050.services.export_service import (
    _attachment_display_filename,
    issue_status_zh,
    severity_zh,
    solution_status_zh,
)

if TYPE_CHECKING:
    import duckdb

    from bot050.persistence.models import Citation, Scene

SceneHtmlLayout = Literal["brief", "detailed"]

DENSE_NODE_THRESHOLD = 48
DENSE_EDGE_LABEL_THRESHOLD = 72


@dataclass(frozen=True)
class SnapshotSource:
    doc_id: str
    filename: str
    kind: str
    is_resolved: bool = True


@dataclass(frozen=True)
class SnapshotEntity:
    id: str
    label: str
    node_kind: str
    actor_type: str
    description: str | None
    aliases: list[str]
    tags: list[str]
    source_refs: list[str]
    citations: list[Citation]


@dataclass(frozen=True)
class SnapshotRelation:
    id: str
    label: str
    src_id: str
    dst_id: str
    src_label: str
    dst_label: str
    interaction_type: str
    direction: str
    description: str | None
    tags: list[str]
    source_refs: list[str]
    citations: list[Citation]


@dataclass(frozen=True)
class SnapshotGroup:
    id: str
    label: str
    semantic_type: str
    description: str | None
    member_node_ids: list[str]
    member_labels: list[str]
    tags: list[str]
    source_refs: list[str]


@dataclass(frozen=True)
class SnapshotSolution:
    id: str
    label: str
    description: str | None
    status: str
    status_zh: str
    source_filenames: list[str]
    tags: list[str]
    source_refs: list[str]
    citations: list[Citation]


@dataclass(frozen=True)
class SnapshotIssue:
    id: str
    label: str
    severity: str
    severity_zh: str
    status: str
    status_zh: str
    description: str | None
    anchored_entity_ids: list[str]
    anchored_relation_ids: list[str]
    anchored_entity_labels: list[str]
    anchored_relation_labels: list[str]
    source_filenames: list[str]
    tags: list[str]
    source_refs: list[str]
    citations: list[Citation]
    solutions: list[SnapshotSolution] = field(default_factory=list)


@dataclass(frozen=True)
class SceneSnapshot:
    scene: Scene
    generated_at: datetime
    entities: list[SnapshotEntity]
    relations: list[SnapshotRelation]
    groups: list[SnapshotGroup]
    issues: list[SnapshotIssue]
    sources: list[SnapshotSource]

    @property
    def solution_count(self) -> int:
        return sum(len(issue.solutions) for issue in self.issues)


def build_scene_snapshot(conn: duckdb.DuckDBPyConnection, scene_id: str) -> SceneSnapshot:
    """Collect a full read-only scene snapshot for expert review."""

    try:
        scene = ScenesRepo(conn).get(scene_id)
    except RepoNotFound as exc:
        raise NotFoundError("SCENE_NOT_FOUND", str(exc)) from exc
    if scene.deleted_at is not None:
        raise NotFoundError("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")

    entities_repo = EntitiesRepo(conn)
    relations = RelationsRepo(conn).list_by_scene(scene_id)
    groups = GroupsRepo(conn).list_by_scene(scene_id)
    issues = IssuesRepo(conn).list_by_scene(scene_id)
    solutions_repo = SolutionsRepo(conn)

    visible_entity_ids: set[str] = set()
    for relation in relations:
        visible_entity_ids.add(relation.src_id)
        visible_entity_ids.add(relation.dst_id)
    for group in groups:
        visible_entity_ids.update(group.member_node_ids)
    for issue in issues:
        visible_entity_ids.update(issue.anchored_entity_ids)

    raw_entities = []
    for entity_id in sorted(visible_entity_ids):
        try:
            entity = entities_repo.get(entity_id)
        except RepoNotFound:
            continue
        if entity.deleted_at is None:
            raw_entities.append(entity)
            visible_entity_ids.update(entity.sub_entity_ids)

    # Pull child entities that were discovered through sub_entity_ids.
    seen_entity_ids = {entity.id for entity in raw_entities}
    for entity_id in sorted(visible_entity_ids - seen_entity_ids):
        try:
            entity = entities_repo.get(entity_id)
        except RepoNotFound:
            continue
        if entity.deleted_at is None:
            raw_entities.append(entity)

    raw_entities.sort(key=lambda item: item.created_at)
    entity_labels = {entity.id: entity.label for entity in raw_entities}
    relation_labels = {relation.id: relation.label for relation in relations}

    filename_map, sources = _build_source_map(conn, scene_id)

    def source_names(doc_ids: list[str], citations: list[Citation]) -> list[str]:
        ordered: list[str] = []
        seen: set[str] = set()
        for citation in citations:
            if citation.doc_id not in seen:
                ordered.append(filename_map.get(citation.doc_id, f"[未知文档 {citation.doc_id[:8]}]"))
                seen.add(citation.doc_id)
        for doc_id in doc_ids:
            if doc_id not in seen:
                ordered.append(filename_map.get(doc_id, f"[未知文档 {doc_id[:8]}]"))
                seen.add(doc_id)
        return ordered

    snapshot_entities = [
        SnapshotEntity(
            id=entity.id,
            label=entity.label,
            node_kind=entity.node_kind.value,
            actor_type=entity.actor_type,
            description=entity.description_short,
            aliases=entity.aliases,
            tags=entity.tags,
            source_refs=entity.source_refs,
            citations=entity.citations,
        )
        for entity in raw_entities
    ]
    snapshot_relations = [
        SnapshotRelation(
            id=relation.id,
            label=relation.label,
            src_id=relation.src_id,
            dst_id=relation.dst_id,
            src_label=entity_labels.get(relation.src_id, relation.src_id[:8]),
            dst_label=entity_labels.get(relation.dst_id, relation.dst_id[:8]),
            interaction_type=relation.interaction_type.value,
            direction=relation.direction.value,
            description=relation.description_short,
            tags=relation.tags,
            source_refs=relation.source_refs,
            citations=relation.citations,
        )
        for relation in relations
    ]
    snapshot_groups = [
        SnapshotGroup(
            id=group.id,
            label=group.label,
            semantic_type=group.semantic_type.value,
            description=group.description,
            member_node_ids=group.member_node_ids,
            member_labels=[
                entity_labels.get(member_id, member_id[:8]) for member_id in group.member_node_ids
            ],
            tags=group.tags,
            source_refs=group.source_refs,
        )
        for group in groups
    ]
    snapshot_issues: list[SnapshotIssue] = []
    for issue in issues:
        solutions = [
            SnapshotSolution(
                id=solution.id,
                label=solution.label,
                description=solution.description,
                status=solution.status,
                status_zh=solution_status_zh(solution.status),
                source_filenames=source_names(solution.source_doc_ids, solution.citations),
                tags=solution.tags,
                source_refs=solution.source_refs,
                citations=solution.citations,
            )
            for solution in solutions_repo.list_by_issue(issue.id)
        ]
        snapshot_issues.append(
            SnapshotIssue(
                id=issue.id,
                label=issue.label,
                severity=issue.severity.value,
                severity_zh=severity_zh(issue.severity.value),
                status=issue.status.value,
                status_zh=issue_status_zh(issue.status.value),
                description=issue.description,
                anchored_entity_ids=issue.anchored_entity_ids,
                anchored_relation_ids=issue.anchored_relation_ids,
                anchored_entity_labels=[
                    entity_labels.get(entity_id, entity_id[:8])
                    for entity_id in issue.anchored_entity_ids
                ],
                anchored_relation_labels=[
                    relation_labels.get(relation_id, relation_id[:8])
                    for relation_id in issue.anchored_relation_ids
                ],
                source_filenames=source_names(issue.source_doc_ids, issue.citations),
                tags=issue.tags,
                source_refs=issue.source_refs,
                citations=issue.citations,
                solutions=solutions,
            )
        )

    return SceneSnapshot(
        scene=scene,
        generated_at=datetime.now(tz=UTC),
        entities=snapshot_entities,
        relations=snapshot_relations,
        groups=snapshot_groups,
        issues=snapshot_issues,
        sources=sources,
    )


def _build_source_map(
    conn: duckdb.DuckDBPyConnection,
    scene_id: str,
) -> tuple[dict[str, str], list[SnapshotSource]]:
    filename_map: dict[str, str] = {}
    sources: list[SnapshotSource] = []
    for doc in DocumentsRepo(conn).list_by_scene(scene_id):
        filename_map[doc.id] = doc.filename
        sources.append(SnapshotSource(doc_id=doc.id, filename=doc.filename, kind="document"))
    for attachment in AttachmentsRepo(conn).list_by_scene(scene_id):
        filename = _attachment_display_filename(attachment.storage_path, attachment.filename)
        filename_map.setdefault(attachment.id, filename)
        sources.append(SnapshotSource(doc_id=attachment.id, filename=filename, kind="attachment"))
    sources.sort(key=lambda item: (item.kind, item.filename))
    return filename_map, sources


def render_scene_snapshot_html(snapshot: SceneSnapshot, *, layout: SceneHtmlLayout) -> bytes:
    layout_label = "专家速读版" if layout == "brief" else "全量审阅版"
    payload = _snapshot_payload(snapshot, layout=layout)
    parts = [
        "<!doctype html>",
        '<html lang="zh-CN">',
        "<head>",
        '<meta charset="utf-8" />',
        '<meta name="viewport" content="width=device-width, initial-scale=1" />',
        f"<title>{_e(snapshot.scene.name)} - 交互式 HTML Scene 图谱快照</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        f'<body class="layout-{layout} interactive-snapshot">',
        '<main class="snapshot-shell">',
        _hero(snapshot, layout_label),
        _metrics_bar(snapshot),
        """
<section class="snapshot-grid" aria-label="离线图谱查看器">
  <section class="graph-pane">
    <div class="graph-toolbar" aria-label="图谱工具栏">
      <button type="button" id="fit-graph" title="适配画布">适配</button>
      <button type="button" id="reset-positions" title="恢复导出时布局">重排</button>
      <span>拖动节点可临时调整位置；滚轮缩放、空白处拖动画布；选中或悬停节点/关系查看详情；全量归属框默认隐藏。</span>
    </div>
    <svg id="scene-graph" data-draggable="nodes" role="img" aria-label="可拖动的离线政策图谱"></svg>
    <div id="hover-card" class="hover-card" hidden></div>
  </section>
  <aside id="detail-panel" class="detail-panel" aria-live="polite">
    <div class="detail-empty">选中节点、关系、归属、问题或来源材料查看详情叙述。</div>
  </aside>
</section>
""",
        _review_index(snapshot),
        f'<script id="snapshot-data" type="application/json">{_json_script(payload)}</script>',
        f"<script>{_JS}</script>",
        "</main>",
        "</body>",
        "</html>",
    ]
    return "\n".join(parts).encode("utf-8")


def _hero(snapshot: SceneSnapshot, layout_label: str) -> str:
    scene = snapshot.scene
    description = scene.description or "未填写场景描述。"
    generated = snapshot.generated_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return f"""
<header class="hero">
  <div>
    <p class="eyebrow">交互式 HTML Scene 图谱快照 · {layout_label}</p>
    <h1>{_e(scene.name)}</h1>
    <p class="lead">{_e(description)}</p>
  </div>
  <aside class="notice">
    <strong>展示说明</strong>
    <p>本文件不连接 BOT050 API，不具备编辑、回写、删除、保存或同步接口；仅保留拖动、悬停、选中与详情查看。</p>
    <p class="muted">生成时间：{_e(generated)}</p>
  </aside>
</header>
"""


def _metrics_bar(snapshot: SceneSnapshot) -> str:
    return f"""
<section class="metrics" aria-label="图谱总览">
  {_metric("实体节点", len(snapshot.entities))}
  {_metric("关系边", len(snapshot.relations))}
  {_metric("归属分组", len(snapshot.groups))}
  {_metric("问题", len(snapshot.issues))}
  {_metric("解决方案", snapshot.solution_count)}
  {_metric("来源材料", len(snapshot.sources))}
</section>
"""


def _review_index(snapshot: SceneSnapshot) -> str:
    groups = "".join(
        f"<li><button type=\"button\" data-select-kind=\"group\" data-select-id=\"{_e(group.id)}\">"
        f"{_e(group.label)}<span>{_e('、'.join(group.member_labels) or '暂无成员')}</span></button></li>"
        for group in snapshot.groups
    )
    issues = "".join(
        f"<li><button type=\"button\" data-select-kind=\"issue\" data-select-id=\"{_e(issue.id)}\">"
        f"{_e(issue.label)}<span>{_e(issue.severity_zh)} · {len(issue.solutions)} 个方案</span></button></li>"
        for issue in snapshot.issues
    )
    sources = "".join(
        f"<li><button type=\"button\" data-select-kind=\"source\" data-select-id=\"{_e(source.doc_id)}\">"
        f"{_e(source.filename)}<span>{_e(source.kind)}</span></button></li>"
        for source in snapshot.sources
    )
    return f"""
<section class="review-index" aria-label="专家评估索引">
  <article>
    <h2>归属分组</h2>
    <ul>{groups or '<li class="empty">暂无记录</li>'}</ul>
  </article>
  <article>
    <h2>问题与解决方案</h2>
    <ul>{issues or '<li class="empty">暂无记录</li>'}</ul>
  </article>
  <article>
    <h2>来源材料</h2>
    <ul>{sources or '<li class="empty">暂无记录</li>'}</ul>
  </article>
</section>
"""


def _snapshot_payload(snapshot: SceneSnapshot, *, layout: SceneHtmlLayout) -> dict[str, object]:
    rendering = _rendering_config(snapshot)
    positions = _initial_positions(
        snapshot.entities,
        snapshot.relations,
        compact=rendering["node_mode"] == "compact",
    )
    degree_by_entity = _relation_degree_by_entity(snapshot.entities, snapshot.relations)
    max_degree = max(degree_by_entity.values(), default=0)
    issue_count_by_entity = {entity.id: 0 for entity in snapshot.entities}
    issue_count_by_relation = {relation.id: 0 for relation in snapshot.relations}
    for issue in snapshot.issues:
        for entity_id in issue.anchored_entity_ids:
            if entity_id in issue_count_by_entity:
                issue_count_by_entity[entity_id] += 1
        for relation_id in issue.anchored_relation_ids:
            if relation_id in issue_count_by_relation:
                issue_count_by_relation[relation_id] += 1

    return {
        "readonly": True,
        "layout": layout,
        "rendering": rendering,
        "scene": {
            "id": snapshot.scene.id,
            "name": snapshot.scene.name,
            "description": snapshot.scene.description,
            "generated_at": snapshot.generated_at.astimezone(UTC).isoformat(),
        },
        "nodes": [
            {
                "id": entity.id,
                "label": entity.label,
                "node_kind": entity.node_kind,
                "actor_type": entity.actor_type,
                "description": entity.description,
                "aliases": entity.aliases,
                "tags": entity.tags,
                "source_refs": entity.source_refs,
                "citations": [_citation_payload(citation) for citation in entity.citations],
                "x": positions[entity.id][0],
                "y": positions[entity.id][1],
                "relationship_degree": degree_by_entity.get(entity.id, 0),
                "relationship_size_tier": _relationship_size_tier(
                    degree_by_entity.get(entity.id, 0),
                    max_degree,
                ),
                "issue_count": issue_count_by_entity.get(entity.id, 0),
            }
            for entity in snapshot.entities
        ],
        "relations": [
            {
                "id": relation.id,
                "label": relation.label,
                "title": f"{relation.src_label} → {relation.dst_label}",
                "src_id": relation.src_id,
                "dst_id": relation.dst_id,
                "src_label": relation.src_label,
                "dst_label": relation.dst_label,
                "interaction_type": relation.interaction_type,
                "direction": relation.direction,
                "description": relation.description,
                "tags": relation.tags,
                "source_refs": relation.source_refs,
                "citations": [_citation_payload(citation) for citation in relation.citations],
                "issue_count": issue_count_by_relation.get(relation.id, 0),
            }
            for relation in snapshot.relations
        ],
        "groups": [
            {
                "id": group.id,
                "label": group.label,
                "semantic_type": group.semantic_type,
                "description": group.description,
                "member_node_ids": group.member_node_ids,
                "member_labels": group.member_labels,
                "member_text": "、".join(group.member_labels),
                "tags": group.tags,
                "source_refs": group.source_refs,
            }
            for group in snapshot.groups
        ],
        "issues": [
            {
                "id": issue.id,
                "label": issue.label,
                "severity": issue.severity,
                "severity_zh": issue.severity_zh,
                "status": issue.status,
                "status_zh": issue.status_zh,
                "description": issue.description,
                "anchored_entity_ids": issue.anchored_entity_ids,
                "anchored_relation_ids": issue.anchored_relation_ids,
                "anchored_entity_labels": issue.anchored_entity_labels,
                "anchored_relation_labels": issue.anchored_relation_labels,
                "source_filenames": issue.source_filenames,
                "tags": issue.tags,
                "source_refs": issue.source_refs,
                "citations": [_citation_payload(citation) for citation in issue.citations],
                "solutions": [
                    {
                        "id": solution.id,
                        "label": solution.label,
                        "description": solution.description,
                        "status": solution.status,
                        "status_zh": solution.status_zh,
                        "source_filenames": solution.source_filenames,
                        "tags": solution.tags,
                        "source_refs": solution.source_refs,
                        "citations": [
                            _citation_payload(citation) for citation in solution.citations
                        ],
                    }
                    for solution in issue.solutions
                ],
            }
            for issue in snapshot.issues
        ],
        "sources": [
            {
                "id": source.doc_id,
                "filename": source.filename,
                "kind": source.kind,
                "is_resolved": source.is_resolved,
            }
            for source in snapshot.sources
        ],
    }


def _rendering_config(snapshot: SceneSnapshot) -> dict[str, str]:
    is_dense = (
        len(snapshot.entities) >= DENSE_NODE_THRESHOLD
        or len(snapshot.relations) >= DENSE_EDGE_LABEL_THRESHOLD
    )
    return {
        "node_mode": "compact" if is_dense else "card",
        "edge_label_mode": "selected_only" if is_dense else "always",
        "group_mode": "selected_only",
        "initial_fit": "content_bounds",
        "density_note": "全量归属框默认隐藏，选中归属索引后只显示当前归属范围；密集图谱默认隐藏边标签。",
    }


def _initial_positions(
    entities: list[SnapshotEntity],
    relations: list[SnapshotRelation],
    *,
    compact: bool,
) -> dict[str, tuple[float, float]]:
    if not entities:
        return {}
    if len(entities) == 1:
        return {entities[0].id: (560, 320)}

    if compact or len(entities) > 12:
        return _degree_centric_positions(entities, relations, compact=compact)

    radius_x = max(260, min(520, 110 + len(entities) * 24))
    radius_y = max(180, min(360, 80 + len(entities) * 18))
    center_x = 620
    center_y = 360
    positions: dict[str, tuple[float, float]] = {}
    for index, entity in enumerate(entities):
        angle = (2 * math.pi * index / len(entities)) - math.pi / 2
        positions[entity.id] = (
            round(center_x + radius_x * math.cos(angle), 2),
            round(center_y + radius_y * math.sin(angle), 2),
        )
    return positions


def _relation_degree_by_entity(
    entities: list[SnapshotEntity],
    relations: list[SnapshotRelation],
    *,
    include_self_loops: bool = False,
) -> dict[str, int]:
    degrees = {entity.id: 0 for entity in entities}
    for relation in relations:
        if relation.src_id not in degrees or relation.dst_id not in degrees:
            continue
        if relation.src_id == relation.dst_id and not include_self_loops:
            continue
        degrees[relation.src_id] += 1
        if relation.dst_id != relation.src_id:
            degrees[relation.dst_id] += 1
    return degrees


def _relationship_size_tier(degree: int, max_degree: int) -> int:
    if max_degree <= 0 or degree <= 0:
        return 1
    return min(5, max(1, math.ceil((degree / max_degree) * 5)))


def _degree_centric_positions(
    entities: list[SnapshotEntity],
    relations: list[SnapshotRelation],
    *,
    compact: bool,
) -> dict[str, tuple[float, float]]:
    degree = _relation_degree_by_entity(entities, relations)
    center_x = 620.0
    center_y = 360.0
    spacing = 64.0 if compact else 218.0
    ordered = sorted(
        enumerate(entities),
        key=lambda item: (
            -degree.get(item[1].id, 0),
            item[1].actor_type or "",
            item[1].node_kind or "",
            item[1].label,
            item[0],
        ),
    )
    positions: dict[str, tuple[float, float]] = {}

    ring = 0
    used_on_ring = 0
    ring_capacity = 0
    ring_start_angle = -math.pi / 2
    for ordinal, (_, entity) in enumerate(ordered):
        if ordinal == 0:
            positions[entity.id] = (center_x, center_y)
            continue
        if used_on_ring >= ring_capacity:
            ring += 1
            used_on_ring = 0
            radius = spacing * (ring + 0.35)
            ring_capacity = max(6, int((2 * math.pi * radius) / spacing))
            ring_start_angle += math.pi / max(4, ring_capacity)
        radius = spacing * (ring + 0.35)
        angle = ring_start_angle + (2 * math.pi * used_on_ring / ring_capacity)
        # A tiny deterministic radial wobble prevents perfectly collinear edge bundles.
        wobble = ((ordinal * 37) % 11 - 5) * (1.4 if compact else 3.2)
        positions[entity.id] = (
            center_x + (radius + wobble) * math.cos(angle),
            center_y + (radius + wobble) * math.sin(angle),
        )
        used_on_ring += 1

    _resolve_snapshot_overlaps(positions, entities, compact=compact)
    min_x = min(x for x, _ in positions.values())
    min_y = min(y for _, y in positions.values())
    if min_x < 90 or min_y < 90:
        shift_x = max(0.0, 90.0 - min_x)
        shift_y = max(0.0, 90.0 - min_y)
        positions = {
            entity_id: (x + shift_x, y + shift_y)
            for entity_id, (x, y) in positions.items()
        }
    return {entity_id: (round(x, 2), round(y, 2)) for entity_id, (x, y) in positions.items()}


def _resolve_snapshot_overlaps(
    positions: dict[str, tuple[float, float]],
    entities: list[SnapshotEntity],
    *,
    compact: bool,
) -> None:
    ids = [entity.id for entity in entities if entity.id in positions]
    min_distance = 54.0 if compact else 194.0
    for _ in range(180):
        moved = False
        for left_idx, left_id in enumerate(ids):
            for right_id in ids[left_idx + 1 :]:
                lx, ly = positions[left_id]
                rx, ry = positions[right_id]
                dx = rx - lx
                dy = ry - ly
                distance = math.hypot(dx, dy)
                if distance >= min_distance:
                    continue
                if distance == 0:
                    dx = ((left_idx * 17) % 7) - 3 or 1
                    dy = ((left_idx * 29) % 9) - 4 or 1
                    distance = math.hypot(dx, dy)
                push = (min_distance - distance) / 2
                ux = dx / distance
                uy = dy / distance
                positions[left_id] = (lx - ux * push, ly - uy * push)
                positions[right_id] = (rx + ux * push, ry + uy * push)
                moved = True
        if not moved:
            return


def _citation_payload(citation: Citation) -> dict[str, object]:
    return {
        "doc_id": citation.doc_id,
        "snippet": citation.snippet,
        "offset_start": citation.offset_start,
        "offset_end": citation.offset_end,
        "note": citation.note,
    }


def _json_script(payload: dict[str, object]) -> str:
    return (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def _metric(label: str, value: int) -> str:
    return f'<div class="metric"><span>{_e(label)}</span><strong>{value}</strong></div>'


def _e(value: object) -> str:
    return escape(str(value), quote=True)


_CSS = """
:root {
  color-scheme: light;
  --ink: #18202f;
  --muted: #5c6675;
  --line: #d7dde7;
  --panel: #ffffff;
  --soft: #f5f7fb;
  --accent: #1f6fb5;
  --accent-soft: #e8f1fb;
  --warn: #8a5a00;
  --danger: #b42318;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: #edf2f7;
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Microsoft YaHei", Arial, sans-serif;
  line-height: 1.5;
}
.snapshot-shell { width: min(1440px, calc(100vw - 32px)); margin: 0 auto; padding: 20px 0 34px; }
.hero {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 360px;
  gap: 12px;
  align-items: stretch;
  margin-bottom: 12px;
}
.hero > div, .notice, .metric, .graph-pane, .detail-panel, .review-index article {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 10px;
  box-shadow: 0 8px 24px rgba(31, 52, 78, 0.08);
}
.hero > div { padding: 20px 22px; }
.notice { padding: 16px 18px; }
.eyebrow { margin: 0 0 8px; color: var(--accent); font-size: 13px; font-weight: 700; }
h1 { margin: 0; font-size: 28px; line-height: 1.2; letter-spacing: 0; }
.lead { margin: 14px 0 0; color: var(--muted); font-size: 15px; }
.notice strong { display: block; margin-bottom: 8px; color: var(--warn); }
.notice p { margin: 0 0 8px; font-size: 13px; color: var(--muted); }
.muted { color: var(--muted); }
.metrics { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 8px; margin-bottom: 12px; }
.metric { padding: 10px 12px; }
.metric span { display: block; color: var(--muted); font-size: 12px; }
.metric strong { display: block; margin-top: 2px; font-size: 22px; color: #123d63; }
.snapshot-grid { display: grid; grid-template-columns: minmax(0, 1fr) 360px; gap: 12px; align-items: stretch; }
.graph-pane { position: relative; min-height: 720px; overflow: hidden; }
.graph-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 42px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--line);
  color: var(--muted);
  font-size: 12px;
}
.graph-toolbar button {
  border: 1px solid #c9d5e3;
  background: #fff;
  color: #164c7d;
  border-radius: 6px;
  padding: 4px 9px;
  font-size: 12px;
  cursor: pointer;
}
.graph-toolbar button:hover { background: var(--accent-soft); }
#scene-graph { display: block; width: 100%; height: 678px; background: #f8fafc; touch-action: none; cursor: grab; }
#scene-graph.is-panning { cursor: grabbing; }
.group-hull { fill: rgba(31, 111, 181, 0.06); stroke: rgba(31, 111, 181, 0.48); stroke-dasharray: 7 5; stroke-width: 2; cursor: pointer; }
.group-label { fill: #35658e; font-size: 12px; font-weight: 700; pointer-events: none; }
.edge-line { stroke: #7990a8; stroke-width: 2.2; marker-end: url(#arrow); }
#scene-graph.is-compact .edge-line { stroke-opacity: 0.28; stroke-width: 1.45; }
.edge-hit { stroke: transparent; stroke-width: 18; cursor: pointer; }
.edge-label { fill: #48566a; font-size: 12px; font-weight: 650; paint-order: stroke; stroke: #fff; stroke-width: 4px; cursor: pointer; }
.edge.is-selected .edge-line, .edge.is-hovered .edge-line { stroke: #1f6fb5; stroke-width: 3.2; }
.edge.is-in-visible-group .edge-line { stroke: #2f855a; stroke-opacity: 0.78; stroke-width: 2.1; }
.edge.is-in-visible-issue .edge-line { stroke: #b42318; stroke-opacity: 0.9; stroke-width: 2.7; }
.node { cursor: grab; }
.node.is-dragging { cursor: grabbing; }
.node-card { fill: #fff; stroke: #cbd6e3; stroke-width: 1.4; filter: drop-shadow(0 7px 10px rgba(22, 44, 72, 0.12)); }
.node.is-selected .node-card, .node.is-hovered .node-card { stroke: #1f6fb5; stroke-width: 2.4; }
.node.is-in-visible-issue .node-card { stroke: #b42318; stroke-width: 2.8; }
.node-title { fill: #142033; font-size: 13px; font-weight: 750; pointer-events: none; }
.node-subtitle { fill: #657386; font-size: 10px; pointer-events: none; }
.node-dot { fill: #fff; stroke: #62758d; stroke-width: 2; filter: drop-shadow(0 5px 8px rgba(22, 44, 72, 0.14)); }
.node-label { fill: #142033; font-size: 11px; font-weight: 750; paint-order: stroke; stroke: #fff; stroke-width: 4px; pointer-events: none; }
.node.is-selected .node-dot, .node.is-hovered .node-dot { stroke: #1f6fb5; stroke-width: 3.2; }
.node.is-in-visible-group .node-dot { fill: #f0fff4; stroke: #2f855a; stroke-width: 2.7; }
.node.is-in-visible-issue .node-dot { fill: #fff7ed; stroke: #b42318; stroke-width: 3; }
.issue-dot { fill: var(--danger); stroke: #fff; stroke-width: 1.5; pointer-events: none; }
.issue-count { fill: #fff; font-size: 10px; font-weight: 800; pointer-events: none; text-anchor: middle; dominant-baseline: central; }
.hover-card {
  position: fixed;
  z-index: 20;
  max-width: 320px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 16px 40px rgba(16, 24, 40, 0.16);
  padding: 10px 12px;
  font-size: 12px;
  pointer-events: none;
}
.hover-card strong { display: block; color: #102a43; margin-bottom: 3px; }
.hover-card p { margin: 0; color: var(--muted); }
.detail-panel { min-height: 720px; max-height: 720px; overflow: auto; padding: 16px; }
.detail-empty { color: var(--muted); font-size: 13px; }
.detail-panel h2 { margin: 0 0 4px; color: #102a43; font-size: 18px; line-height: 1.25; }
.detail-panel h3 { margin: 16px 0 8px; color: #164c7d; font-size: 13px; }
.detail-kind { margin: 0 0 12px; color: var(--accent); font-size: 12px; font-weight: 700; }
.detail-desc { margin: 0 0 14px; color: #2e3b4e; font-size: 13px; }
.detail-row { display: grid; grid-template-columns: 88px minmax(0, 1fr); gap: 10px; padding: 7px 0; border-top: 1px solid #edf1f6; font-size: 12px; }
.detail-row span { color: var(--muted); font-weight: 700; }
.detail-row p { margin: 0; overflow-wrap: anywhere; }
.chips { display: flex; flex-wrap: wrap; gap: 4px; }
.chip { display: inline-flex; align-items: center; min-height: 19px; padding: 1px 7px; border-radius: 999px; background: #edf2f7; color: #243244; font-size: 11px; font-weight: 650; }
.linked-list { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; }
.linked-list button {
  width: 100%;
  border: 1px solid #dbe3ee;
  background: #fff;
  border-radius: 7px;
  padding: 8px 9px;
  text-align: left;
  color: #1f2a37;
  cursor: pointer;
}
.linked-list button:hover { border-color: #9fc2e4; background: #f7fbff; }
.linked-list small { display: block; margin-top: 2px; color: var(--muted); }
.review-index { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-top: 12px; }
.review-index article { padding: 14px; }
.review-index h2 { margin: 0 0 10px; color: #164c7d; font-size: 15px; }
.review-index ul { margin: 0; padding: 0; list-style: none; display: grid; gap: 6px; }
.review-index button {
  width: 100%;
  border: 1px solid #dbe3ee;
  border-radius: 7px;
  background: #fff;
  padding: 8px 9px;
  text-align: left;
  color: #1f2a37;
  cursor: pointer;
}
.review-index button:hover { border-color: #9fc2e4; background: #f7fbff; }
.review-index span { display: block; margin-top: 2px; color: var(--muted); font-size: 11px; overflow-wrap: anywhere; }
code { font-family: "SFMono-Regular", Consolas, monospace; font-size: 0.92em; }
.empty { color: var(--muted); }
.layout-brief .snapshot-grid { grid-template-columns: minmax(0, 1fr) 300px; }
.layout-brief .graph-pane, .layout-brief .detail-panel { min-height: 640px; max-height: 640px; }
.layout-brief #scene-graph { height: 598px; }
.layout-brief .review-index { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.layout-brief .detail-row:nth-of-type(n+7), .layout-brief .citations-block { display: none; }
@media print {
  body { background: #fff; }
  .snapshot-shell { width: auto; padding: 0; }
  .hero > div, .notice, .metric, .graph-pane, .detail-panel, .review-index article { box-shadow: none; break-inside: avoid; }
}
@media (max-width: 980px) {
  .snapshot-shell { width: min(100vw - 20px, 780px); }
  .hero, .metrics, .snapshot-grid, .layout-brief .snapshot-grid, .review-index { grid-template-columns: 1fr; }
  .detail-panel { min-height: 360px; max-height: none; }
}
"""


_JS = r"""
(() => {
  const dataEl = document.getElementById("snapshot-data");
  const svg = document.getElementById("scene-graph");
  const detailPanel = document.getElementById("detail-panel");
  const hoverCard = document.getElementById("hover-card");
  const data = JSON.parse(dataEl.textContent || "{}");
  const rendering = data.rendering || {};
  const nodes = new Map((data.nodes || []).map((item) => [item.id, { ...item }]));
  const originalNodes = new Map((data.nodes || []).map((item) => [item.id, { ...item }]));
  const relations = new Map((data.relations || []).map((item) => [item.id, item]));
  const groups = new Map((data.groups || []).map((item) => [item.id, item]));
  const issues = new Map((data.issues || []).map((item) => [item.id, item]));
  const sources = new Map((data.sources || []).map((item) => [item.id, item]));
  const compactNodes = rendering.node_mode === "compact";
  const selectedOnlyEdgeLabels = rendering.edge_label_mode === "selected_only";
  const selectedOnlyGroups = rendering.group_mode === "selected_only";
  const state = {
    selectedKind: "scene",
    selectedId: data.scene?.id || null,
    hoverKind: null,
    hoverId: null,
    visibleGroupId: null,
    visibleIssueId: null,
    viewBox: { x: 0, y: 0, width: 1240, height: 720 },
  };
  let draggingNodeId = null;
  let dragOffset = { x: 0, y: 0 };
  let draggedDistance = 0;
  let panningPointerId = null;
  let panStart = null;
  let pannedDistance = 0;

  const NS = "http://www.w3.org/2000/svg";
  svg.classList.toggle("is-compact", compactNodes);
  svg.setAttribute("viewBox", "0 0 1240 720");
  svg.innerHTML = `
    <defs>
      <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="#7990a8"></path>
      </marker>
    </defs>
    <rect class="graph-bg" x="0" y="0" width="1240" height="720" fill="transparent"></rect>
    <g id="group-layer"></g>
    <g id="edge-layer"></g>
    <g id="node-layer"></g>
  `;
  const groupLayer = svg.querySelector("#group-layer");
  const edgeLayer = svg.querySelector("#edge-layer");
  const nodeLayer = svg.querySelector("#node-layer");
  const graphBg = svg.querySelector(".graph-bg");

  function setViewBox(box) {
    state.viewBox = {
      x: box.x,
      y: box.y,
      width: Math.max(320, box.width),
      height: Math.max(240, box.height),
    };
    svg.setAttribute(
      "viewBox",
      `${state.viewBox.x} ${state.viewBox.y} ${state.viewBox.width} ${state.viewBox.height}`,
    );
    graphBg?.setAttribute("x", String(state.viewBox.x));
    graphBg?.setAttribute("y", String(state.viewBox.y));
    graphBg?.setAttribute("width", String(state.viewBox.width));
    graphBg?.setAttribute("height", String(state.viewBox.height));
  }

  function graphBounds(padding = compactNodes ? 130 : 190) {
    const values = Array.from(nodes.values());
    if (!values.length) return { x: 0, y: 0, width: 1240, height: 720 };
    const minX = Math.min(...values.map((node) => node.x)) - padding;
    const minY = Math.min(...values.map((node) => node.y)) - padding;
    const maxX = Math.max(...values.map((node) => node.x)) + padding;
    const maxY = Math.max(...values.map((node) => node.y)) + padding;
    return {
      x: Math.floor(minX),
      y: Math.floor(minY),
      width: Math.ceil(Math.max(640, maxX - minX)),
      height: Math.ceil(Math.max(420, maxY - minY)),
    };
  }

  function fitGraphToBounds() {
    setViewBox(graphBounds());
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function listText(values, delimiter = "；") {
    const clean = (values || []).filter(Boolean);
    return clean.length ? clean.map(escapeHtml).join(delimiter) : '<span class="muted">未填写</span>';
  }

  function chips(values) {
    const clean = (values || []).filter(Boolean);
    if (!clean.length) return '<span class="muted">未填写</span>';
    return `<div class="chips">${clean.map((item) => `<b class="chip">${escapeHtml(item)}</b>`).join("")}</div>`;
  }

  function row(label, value) {
    return `<div class="detail-row"><span>${escapeHtml(label)}</span><p>${value || '<span class="muted">未填写</span>'}</p></div>`;
  }

  function citationsBlock(citations) {
    if (!citations || citations.length === 0) return "";
    return `
      <section class="citations-block">
        <h3>引用片段</h3>
        <ul class="linked-list">
          ${citations.map((citation) => `
            <li><button type="button" data-select-kind="source" data-select-id="${escapeHtml(citation.doc_id)}">
              <strong>${escapeHtml((citation.doc_id || "").slice(0, 8))}</strong>
              <small>${escapeHtml(citation.note || citation.snippet || "未填写片段")}</small>
            </button></li>
          `).join("")}
        </ul>
      </section>
    `;
  }

  function linkedIssuesFor(kind, id) {
    return (data.issues || []).filter((issue) => {
      if (kind === "entity") return (issue.anchored_entity_ids || []).includes(id);
      if (kind === "relation") return (issue.anchored_relation_ids || []).includes(id);
      return false;
    });
  }

  function linkedIssueList(kind, id) {
    const found = linkedIssuesFor(kind, id);
    if (!found.length) return "";
    return `
      <section>
        <h3>关联问题</h3>
        <ul class="linked-list">
          ${found.map((issue) => `
            <li><button type="button" data-select-kind="issue" data-select-id="${escapeHtml(issue.id)}">
              <strong>${escapeHtml(issue.label)}</strong>
              <small>${escapeHtml(issue.severity_zh)} / ${escapeHtml(issue.status_zh)}</small>
            </button></li>
          `).join("")}
        </ul>
      </section>
    `;
  }

  function solutionsList(issue) {
    if (!issue.solutions || issue.solutions.length === 0) {
      return '<section><h3>解决方案</h3><p class="muted">暂无解决方案</p></section>';
    }
    return `
      <section>
        <h3>解决方案</h3>
        <ul class="linked-list">
          ${issue.solutions.map((solution) => `
            <li><button type="button" data-static-item="solution">
              <strong>${escapeHtml(solution.label)}</strong>
              <small>${escapeHtml(solution.status_zh)} · ${escapeHtml(solution.description || "未填写方案说明")}</small>
            </button></li>
          `).join("")}
        </ul>
      </section>
    `;
  }

  function renderDetail(kind, id) {
    if (kind === "scene") {
      detailPanel.innerHTML = `
        <p class="detail-kind">Scene</p>
        <h2>${escapeHtml(data.scene?.name || "未命名场景")}</h2>
        <p class="detail-desc">${escapeHtml(data.scene?.description || "未填写场景描述。")}</p>
        ${row("交互限制", "离线只读：可拖动、悬停、选中；不可编辑、保存、删除或同步。")}
        ${row("实体节点", String((data.nodes || []).length))}
        ${row("关系边", String((data.relations || []).length))}
        ${row("归属分组", String((data.groups || []).length))}
        ${row("问题", String((data.issues || []).length))}
        ${row("来源材料", String((data.sources || []).length))}
      `;
      return;
    }

    if (kind === "entity") {
      const node = nodes.get(id);
      if (!node) return;
      detailPanel.innerHTML = `
        <p class="detail-kind">实体节点</p>
        <h2>${escapeHtml(node.label)}</h2>
        <p class="detail-desc">${escapeHtml(node.description || "未填写详细叙述。")}</p>
        ${row("类型", `${escapeHtml(node.node_kind)} / ${escapeHtml(node.actor_type)}`)}
        ${row("别名", listText(node.aliases))}
        ${row("标签", chips(node.tags))}
        ${row("来源线索", listText(node.source_refs))}
        ${row("关系密度", `${Number(node.relationship_degree || 0)} 条 / ${Number(node.relationship_size_tier || 1)} 档`)}
        ${row("关联问题数", String(node.issue_count || 0))}
        ${linkedIssueList("entity", id)}
        ${citationsBlock(node.citations)}
      `;
      return;
    }

    if (kind === "relation") {
      const rel = relations.get(id);
      if (!rel) return;
      detailPanel.innerHTML = `
        <p class="detail-kind">关系边</p>
        <h2>${escapeHtml(rel.title)}</h2>
        <p class="detail-desc">${escapeHtml(rel.description || "未填写详细叙述。")}</p>
        ${row("关系标签", escapeHtml(rel.label))}
        ${row("交互类型", escapeHtml(rel.interaction_type))}
        ${row("方向", escapeHtml(rel.direction))}
        ${row("标签", chips(rel.tags))}
        ${row("来源线索", listText(rel.source_refs))}
        ${row("关联问题数", String(rel.issue_count || 0))}
        ${linkedIssueList("relation", id)}
        ${citationsBlock(rel.citations)}
      `;
      return;
    }

    if (kind === "group") {
      const group = groups.get(id);
      if (!group) return;
      detailPanel.innerHTML = `
        <p class="detail-kind">归属分组</p>
        <h2>${escapeHtml(group.label)}</h2>
        <p class="detail-desc">${escapeHtml(group.description || "未填写分组说明。")}</p>
        ${row("分组类型", escapeHtml(group.semantic_type))}
        ${row("成员", listText(group.member_labels, "、"))}
        ${row("标签", chips(group.tags))}
        ${row("来源线索", listText(group.source_refs))}
      `;
      return;
    }

    if (kind === "issue") {
      const issue = issues.get(id);
      if (!issue) return;
      detailPanel.innerHTML = `
        <p class="detail-kind">问题</p>
        <h2>${escapeHtml(issue.label)}</h2>
        <p class="detail-desc">${escapeHtml(issue.description || "未填写问题说明。")}</p>
        ${row("严重程度", `${escapeHtml(issue.severity_zh)} / ${escapeHtml(issue.severity)}`)}
        ${row("状态", `${escapeHtml(issue.status_zh)} / ${escapeHtml(issue.status)}`)}
        ${row("锚定实体", listText(issue.anchored_entity_labels, "、"))}
        ${row("锚定关系", listText(issue.anchored_relation_labels, "、"))}
        ${row("来源文件", listText(issue.source_filenames))}
        ${row("标签", chips(issue.tags))}
        ${solutionsList(issue)}
        ${citationsBlock(issue.citations)}
      `;
      return;
    }

    if (kind === "source") {
      const source = sources.get(id);
      if (!source) return;
      detailPanel.innerHTML = `
        <p class="detail-kind">来源材料</p>
        <h2>${escapeHtml(source.filename)}</h2>
        ${row("类型", escapeHtml(source.kind))}
        ${row("ID", `<code>${escapeHtml(source.id)}</code>`)}
        ${row("状态", source.is_resolved ? "已解析到快照" : "未解析")}
      `;
    }
  }

  function svgPoint(event) {
    const pt = svg.createSVGPoint();
    pt.x = event.clientX;
    pt.y = event.clientY;
    return pt.matrixTransform(svg.getScreenCTM().inverse());
  }

  function relationEndpoints(rel) {
    const source = nodes.get(rel.src_id);
    const target = nodes.get(rel.dst_id);
    if (!source || !target) return null;
    return { source, target };
  }

  function visibleGroup() {
    return state.visibleGroupId ? groups.get(state.visibleGroupId) : null;
  }

  function visibleGroupMemberIds() {
    return new Set(visibleGroup()?.member_node_ids || []);
  }

  function visibleIssue() {
    return state.visibleIssueId ? issues.get(state.visibleIssueId) : null;
  }

  function visibleIssueHighlightSets() {
    const issue = visibleIssue();
    const nodeIds = new Set(issue?.anchored_entity_ids || []);
    const relationIds = new Set(issue?.anchored_relation_ids || []);
    if (!issue) return { nodeIds, relationIds };
    for (const rel of relations.values()) {
      if (nodeIds.has(rel.src_id) && nodeIds.has(rel.dst_id)) relationIds.add(rel.id);
    }
    for (const relId of relationIds) {
      const rel = relations.get(relId);
      if (!rel) continue;
      nodeIds.add(rel.src_id);
      nodeIds.add(rel.dst_id);
    }
    return { nodeIds, relationIds };
  }

  function relationTouchesVisibleGroup(rel) {
    const memberIds = visibleGroupMemberIds();
    return memberIds.has(rel.src_id) || memberIds.has(rel.dst_id);
  }

  function shouldShowEdgeLabel(rel) {
    if (!selectedOnlyEdgeLabels) return true;
    return rel.id === state.selectedId || rel.id === state.hoverId;
  }

  function setSelectedClass() {
    const memberIds = visibleGroupMemberIds();
    const issueSets = visibleIssueHighlightSets();
    svg.querySelectorAll("[data-kind]").forEach((item) => {
      item.classList.toggle(
        "is-selected",
        item.dataset.kind === state.selectedKind && item.dataset.id === state.selectedId,
      );
      item.classList.toggle(
        "is-hovered",
        item.dataset.kind === state.hoverKind && item.dataset.id === state.hoverId,
      );
      if (item.dataset.kind === "entity") {
        item.classList.toggle("is-in-visible-group", memberIds.has(item.dataset.id));
        item.classList.toggle("is-in-visible-issue", issueSets.nodeIds.has(item.dataset.id));
      }
      if (item.dataset.kind === "relation") {
        const rel = relations.get(item.dataset.id);
        item.classList.toggle("is-in-visible-group", rel ? relationTouchesVisibleGroup(rel) : false);
        item.classList.toggle("is-in-visible-issue", issueSets.relationIds.has(item.dataset.id));
      }
    });
  }

  function drawSelectedGroupHull() {
    groupLayer.replaceChildren();
    const groupList = selectedOnlyGroups
      ? [visibleGroup()].filter(Boolean)
      : Array.from(groups.values());
    for (const group of groupList) {
      const members = (group.member_node_ids || []).map((id) => nodes.get(id)).filter(Boolean);
      if (!members.length) continue;
      const padX = compactNodes ? 34 : 105;
      const padY = compactNodes ? 34 : 58;
      const minX = Math.min(...members.map((n) => n.x)) - padX;
      const maxX = Math.max(...members.map((n) => n.x)) + padX;
      const minY = Math.min(...members.map((n) => n.y)) - padY;
      const maxY = Math.max(...members.map((n) => n.y)) + padY;
      const rect = document.createElementNS(NS, "rect");
      rect.setAttribute("class", "group-hull");
      rect.dataset.kind = "group";
      rect.dataset.id = group.id;
      rect.setAttribute("x", String(minX));
      rect.setAttribute("y", String(minY));
      rect.setAttribute("width", String(Math.max(90, maxX - minX)));
      rect.setAttribute("height", String(Math.max(60, maxY - minY)));
      rect.setAttribute("rx", "14");
      rect.addEventListener("click", (event) => {
        event.stopPropagation();
        selectSnapshotItem("group", group.id);
      });
      groupLayer.appendChild(rect);
      const label = document.createElementNS(NS, "text");
      label.setAttribute("class", "group-label");
      label.setAttribute("x", String(minX + 12));
      label.setAttribute("y", String(minY + 21));
      label.textContent = group.label;
      groupLayer.appendChild(label);
    }
  }

  function drawEdges() {
    edgeLayer.replaceChildren();
    for (const rel of relations.values()) {
      const endpoints = relationEndpoints(rel);
      if (!endpoints) continue;
      const { source, target } = endpoints;
      const group = document.createElementNS(NS, "g");
      group.setAttribute("class", "edge");
      group.dataset.kind = "relation";
      group.dataset.id = rel.id;
      const hit = document.createElementNS(NS, "line");
      hit.setAttribute("class", "edge-hit");
      const line = document.createElementNS(NS, "line");
      line.setAttribute("class", "edge-line");
      for (const item of [hit, line]) {
        item.setAttribute("x1", String(source.x));
        item.setAttribute("y1", String(source.y));
        item.setAttribute("x2", String(target.x));
        item.setAttribute("y2", String(target.y));
      }
      group.append(line, hit);
      if (shouldShowEdgeLabel(rel)) {
        const label = document.createElementNS(NS, "text");
        label.setAttribute("class", "edge-label");
        label.setAttribute("x", String((source.x + target.x) / 2));
        label.setAttribute("y", String((source.y + target.y) / 2 - 8));
        label.setAttribute("text-anchor", "middle");
        label.textContent = rel.label || rel.interaction_type;
        group.appendChild(label);
      }
      group.addEventListener("click", (event) => {
        event.stopPropagation();
        selectSnapshotItem("relation", rel.id);
      });
      group.addEventListener("mouseenter", (event) => showHoverCard("relation", rel.id, event));
      group.addEventListener("mousemove", (event) => moveHoverCard(event));
      group.addEventListener("mouseleave", hideHoverCard);
      edgeLayer.appendChild(group);
    }
  }

  function drawNodes() {
    nodeLayer.replaceChildren();
    for (const node of nodes.values()) {
      const relationshipTier = Math.min(5, Math.max(1, Number(node.relationship_size_tier || 1)));
      const group = document.createElementNS(NS, "g");
      group.setAttribute("class", "node");
      group.dataset.kind = "entity";
      group.dataset.id = node.id;
      group.setAttribute("transform", `translate(${node.x} ${node.y})`);
      group.setAttribute("role", "button");
      group.setAttribute("tabindex", "0");
      if (compactNodes) {
        const radius = 8 + relationshipTier * 1.25;
        const dot = document.createElementNS(NS, "circle");
        dot.setAttribute("class", "node-dot");
        dot.setAttribute("r", String(radius.toFixed(1)));
        group.appendChild(dot);
        if (
          node.id === state.selectedId ||
          node.id === state.hoverId ||
          visibleGroupMemberIds().has(node.id) ||
          visibleIssueHighlightSets().nodeIds.has(node.id)
        ) {
          const title = document.createElementNS(NS, "text");
          title.setAttribute("class", "node-label");
          title.setAttribute("text-anchor", "middle");
          title.setAttribute("y", "-18");
          title.textContent = node.label;
          group.appendChild(title);
        }
      } else {
        const cardScale = 0.88 + relationshipTier * 0.04;
        const cardWidth = 164 * cardScale;
        const cardHeight = 60 * cardScale;
        const card = document.createElementNS(NS, "rect");
        card.setAttribute("class", "node-card");
        card.setAttribute("x", String(-cardWidth / 2));
        card.setAttribute("y", String(-cardHeight / 2));
        card.setAttribute("width", String(cardWidth));
        card.setAttribute("height", String(cardHeight));
        card.setAttribute("rx", "9");
        const title = document.createElementNS(NS, "text");
        title.setAttribute("class", "node-title");
        title.setAttribute("text-anchor", "middle");
        title.setAttribute("y", "-5");
        title.textContent = node.label;
        const subtitle = document.createElementNS(NS, "text");
        subtitle.setAttribute("class", "node-subtitle");
        subtitle.setAttribute("text-anchor", "middle");
        subtitle.setAttribute("y", "15");
        subtitle.textContent = `${node.node_kind} · ${node.actor_type}`;
        group.append(card, title, subtitle);
      }
      if (node.issue_count > 0) {
        const dot = document.createElementNS(NS, "circle");
        dot.setAttribute("class", "issue-dot");
        const badgeX = compactNodes ? 10 + relationshipTier * 0.8 : 72 + relationshipTier * 2.4;
        const badgeY = compactNodes ? -10 - relationshipTier * 0.8 : -24 - relationshipTier * 1.2;
        dot.setAttribute("cx", String(badgeX));
        dot.setAttribute("cy", String(badgeY));
        dot.setAttribute("r", compactNodes ? "7" : "11");
        const count = document.createElementNS(NS, "text");
        count.setAttribute("class", "issue-count");
        count.setAttribute("x", String(badgeX));
        count.setAttribute("y", String(badgeY));
        count.textContent = String(node.issue_count);
        group.append(dot, count);
      }
      group.addEventListener("pointerdown", (event) => onNodePointerDown(event, node.id));
      group.addEventListener("click", (event) => {
        event.stopPropagation();
        if (draggedDistance < 4) selectSnapshotItem("entity", node.id);
      });
      group.addEventListener("mouseenter", (event) => showHoverCard("entity", node.id, event));
      group.addEventListener("mousemove", (event) => moveHoverCard(event));
      group.addEventListener("mouseleave", hideHoverCard);
      nodeLayer.appendChild(group);
    }
  }

  function draw() {
    drawSelectedGroupHull();
    drawEdges();
    drawNodes();
    setSelectedClass();
  }

  function onNodePointerDown(event, id) {
    const node = nodes.get(id);
    if (!node) return;
    const pt = svgPoint(event);
    draggingNodeId = id;
    draggedDistance = 0;
    dragOffset = { x: pt.x - node.x, y: pt.y - node.y };
    svg.setPointerCapture(event.pointerId);
    const active = svg.querySelector(`[data-kind="entity"][data-id="${CSS.escape(id)}"]`);
    if (active) active.classList.add("is-dragging");
    event.stopPropagation();
    event.preventDefault();
  }

  svg.addEventListener("pointerdown", (event) => {
    if (!(event.target === svg || event.target.classList.contains("graph-bg"))) return;
    panningPointerId = event.pointerId;
    pannedDistance = 0;
    panStart = {
      clientX: event.clientX,
      clientY: event.clientY,
      viewBox: { ...state.viewBox },
    };
    svg.classList.add("is-panning");
    svg.setPointerCapture(event.pointerId);
    event.preventDefault();
  });

  svg.addEventListener("pointermove", (event) => {
    if (draggingNodeId) {
      const node = nodes.get(draggingNodeId);
      if (!node) return;
      const pt = svgPoint(event);
      const nextX = pt.x - dragOffset.x;
      const nextY = pt.y - dragOffset.y;
      draggedDistance += Math.abs(nextX - node.x) + Math.abs(nextY - node.y);
      node.x = nextX;
      node.y = nextY;
      draw();
      return;
    }
    if (panningPointerId !== event.pointerId || !panStart) return;
    const widthScale = state.viewBox.width / Math.max(1, svg.clientWidth);
    const heightScale = state.viewBox.height / Math.max(1, svg.clientHeight);
    const dx = (event.clientX - panStart.clientX) * widthScale;
    const dy = (event.clientY - panStart.clientY) * heightScale;
    pannedDistance += Math.abs(event.movementX) + Math.abs(event.movementY);
    setViewBox({
      x: panStart.viewBox.x - dx,
      y: panStart.viewBox.y - dy,
      width: panStart.viewBox.width,
      height: panStart.viewBox.height,
    });
  });

  svg.addEventListener("pointerup", (event) => {
    if (draggingNodeId) {
      const active = svg.querySelector(`[data-kind="entity"][data-id="${CSS.escape(draggingNodeId)}"]`);
      if (active) active.classList.remove("is-dragging");
    }
    if (panningPointerId === event.pointerId) {
      panningPointerId = null;
      panStart = null;
      svg.classList.remove("is-panning");
    }
    draggingNodeId = null;
    try { svg.releasePointerCapture(event.pointerId); } catch {}
  });

  svg.addEventListener("wheel", (event) => {
    event.preventDefault();
    const pt = svgPoint(event);
    const scale = event.deltaY > 0 ? 1.14 : 0.88;
    const nextWidth = state.viewBox.width * scale;
    const nextHeight = state.viewBox.height * scale;
    setViewBox({
      x: pt.x - (pt.x - state.viewBox.x) * scale,
      y: pt.y - (pt.y - state.viewBox.y) * scale,
      width: nextWidth,
      height: nextHeight,
    });
  }, { passive: false });

  svg.addEventListener("click", (event) => {
    if ((event.target === svg || event.target.classList.contains("graph-bg")) && pannedDistance < 4) {
      selectSnapshotItem("scene", data.scene?.id || null);
    }
  });

  function selectSnapshotItem(kind, id) {
    state.selectedKind = kind;
    state.selectedId = id;
    if (kind === "group") {
      state.visibleGroupId = id;
      state.visibleIssueId = null;
    }
    if (kind === "issue") {
      state.visibleIssueId = id;
      state.visibleGroupId = null;
    }
    if (kind === "scene") {
      state.visibleGroupId = null;
      state.visibleIssueId = null;
    }
    renderDetail(kind, id);
    draw();
  }
  window.selectSnapshotItem = selectSnapshotItem;

  function showHoverCard(kind, id, event) {
    state.hoverKind = kind;
    state.hoverId = id;
    const item = kind === "entity" ? nodes.get(id) : kind === "relation" ? relations.get(id) : groups.get(id);
    if (!item) return;
    const title = kind === "relation" ? item.title : item.label;
    const desc = item.description || item.actor_type || item.interaction_type || item.semantic_type || "未填写详细叙述。";
    hoverCard.innerHTML = `<strong>${escapeHtml(title)}</strong><p>${escapeHtml(desc)}</p>`;
    hoverCard.hidden = false;
    moveHoverCard(event);
    setSelectedClass();
  }
  window.showHoverCard = showHoverCard;

  function moveHoverCard(event) {
    hoverCard.style.left = `${Math.min(window.innerWidth - 340, event.clientX + 14)}px`;
    hoverCard.style.top = `${Math.max(12, event.clientY + 14)}px`;
  }

  function hideHoverCard() {
    state.hoverKind = null;
    state.hoverId = null;
    hoverCard.hidden = true;
    setSelectedClass();
  }

  document.querySelectorAll("[data-select-kind]").forEach((button) => {
    button.addEventListener("click", () => {
      selectSnapshotItem(button.dataset.selectKind, button.dataset.selectId);
    });
  });

  document.getElementById("fit-graph")?.addEventListener("click", () => {
    fitGraphToBounds();
  });

  document.getElementById("reset-positions")?.addEventListener("click", () => {
    for (const [id, original] of originalNodes.entries()) {
      const node = nodes.get(id);
      if (!node) continue;
      node.x = original.x;
      node.y = original.y;
    }
    draw();
    fitGraphToBounds();
  });

  detailPanel.addEventListener("click", (event) => {
    const button = event.target.closest("[data-select-kind]");
    if (!button) return;
    selectSnapshotItem(button.dataset.selectKind, button.dataset.selectId);
  });

  selectSnapshotItem("scene", data.scene?.id || null);
  fitGraphToBounds();
})();
"""
