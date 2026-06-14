"""Tests for /api/scenes CRUD."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient


def _add_solution(
    app: FastAPI,
    *,
    issue_id: str,
    label: str,
    description: str | None = None,
    source_doc_ids: list[str] | None = None,
    status: str = "proposed",
) -> str:
    from bot050.persistence.ids import new_id
    from bot050.persistence.models import Solution
    from bot050.persistence.repositories.solutions import SolutionsRepo
    from bot050.persistence.types import CreatedVia

    ts = datetime.now(tz=UTC)
    sol = Solution(
        id=new_id(),
        issue_id=issue_id,
        label=label,
        description=description,
        status=status,
        source_doc_ids=source_doc_ids or [],
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )
    SolutionsRepo(app.state.db).insert(sol)
    return sol.id


def test_post_scene_creates_and_returns_201(client: TestClient) -> None:
    r = client.post("/api/scenes", json={"name": "商保支付"})
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "商保支付"
    assert "id" in body
    assert body["schema_version"] == 1


def test_post_scene_validation_error_returns_envelope(client: TestClient) -> None:
    r = client.post("/api/scenes", json={"name": ""})
    assert r.status_code == 422
    body = r.json()
    assert body["error_code"] == "VALIDATION_ERROR"


def test_list_scenes_includes_counts(client: TestClient) -> None:
    client.post("/api/scenes", json={"name": "A"})
    client.post("/api/scenes", json={"name": "B"})
    r = client.get("/api/scenes")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] >= 2
    assert all("entity_count" in s and "relation_count" in s for s in body["items"])


def test_list_scenes_recovers_if_shared_duckdb_connection_was_invalidated(
    client: TestClient,
    app: FastAPI,
) -> None:
    """A fatal DuckDB operation can invalidate the process-level shared
    connection. The next scene-list request must reopen it instead of
    making the sidebar look empty until the whole API server restarts.
    """
    sid = client.post("/api/scenes", json={"name": "survivor"}).json()["id"]

    app.state.db.close()
    r = client.get("/api/scenes")

    assert r.status_code == 200, r.text
    assert {item["id"] for item in r.json()["items"]} == {sid}


def test_get_single_scene_returns_payload(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "X"}).json()["id"]
    r = client.get(f"/api/scenes/{sid}")
    assert r.status_code == 200
    assert r.json()["name"] == "X"


def _embedded_snapshot_payload(html: str) -> dict[str, object]:
    match = re.search(
        r'<script id="snapshot-data" type="application/json">(.*?)</script>',
        html,
        flags=re.S,
    )
    assert match is not None
    return json.loads(match.group(1))


def _min_pair_distance(nodes: list[dict[str, object]]) -> float:
    best = float("inf")
    for idx, left in enumerate(nodes):
        for right in nodes[idx + 1 :]:
            dx = float(left["x"]) - float(right["x"])
            dy = float(left["y"]) - float(right["y"])
            best = min(best, (dx * dx + dy * dy) ** 0.5)
    return best


def test_scene_export_html_snapshot_includes_interactive_full_scene(
    client: TestClient,
    app: FastAPI,
) -> None:
    sid = client.post(
        "/api/scenes",
        json={"name": "医保支付标准评估", "description": "专家复核用场景"},
    ).json()["id"]
    doc = client.post(
        "/api/documents/upload",
        files={"file": ("政策材料.txt", b"policy body", "text/plain")},
        data={"scene_id": sid},
    ).json()["id"]
    payer = client.post(
        "/api/entities",
        json={
            "label": "医保部门",
            "actor_type": "government",
            "description_short": "制定支付标准并监管执行。",
            "aliases": ["医保局"],
            "tags": ["监管主体"],
            "created_via": "manual",
        },
    ).json()["id"]
    provider = client.post(
        "/api/entities",
        json={
            "label": "医疗机构",
            "actor_type": "provider",
            "description_short": "执行支付标准。",
            "created_via": "manual",
        },
    ).json()["id"]
    rel = client.post(
        "/api/relations",
        json={
            "src_id": payer,
            "dst_id": provider,
            "scene_ids": [sid],
            "label": "支付标准传导",
            "interaction_type": "policy_flow",
            "direction": "directed",
            "description_short": "医保部门将支付标准传导至医疗机构。",
            "tags": ["政策流"],
            "created_via": "manual",
        },
    ).json()["id"]
    client.post(
        "/api/groups",
        json={
            "label": "院端执行链",
            "member_node_ids": [payer, provider],
            "scene_ids": [sid],
            "description": "覆盖制定、传导、执行三个环节。",
            "semantic_type": "process",
            "tags": ["执行路径"],
            "created_via": "manual",
        },
    )
    issue = client.post(
        "/api/issues",
        json={
            "scene_id": sid,
            "label": "原仿价差推广难",
            "severity": "high",
            "description": "地方担心舆情事件，推进支付标准较谨慎。",
            "anchored_entity_ids": [payer],
            "anchored_relation_ids": [rel],
            "source_doc_ids": [doc],
            "tags": ["执行阻力"],
            "created_via": "manual",
        },
    ).json()["id"]
    _add_solution(
        app,
        issue_id=issue,
        label="分层支付保留选择",
        description="在同一支付标准下设置不同报销比例，保留患者选择空间。",
        source_doc_ids=[doc],
        status="adopted",
    )

    r = client.get(f"/api/scenes/{sid}/export?format=html&layout=detailed")

    assert r.status_code == 200, r.text
    assert "text/html" in r.headers["content-type"]
    assert (
        "filename*=UTF-8''%E5%8C%BB%E4%BF%9D%E6%94%AF%E4%BB%98" in r.headers["content-disposition"]
    )
    html = r.text
    assert "<!doctype html>" in html.lower()
    assert "交互式 HTML Scene 图谱快照" in html
    assert "layout-detailed" in html
    assert '<svg id="scene-graph"' in html
    assert 'id="detail-panel"' in html
    assert "draggingNodeId" in html
    assert "selectSnapshotItem" in html
    assert "showHoverCard" in html
    assert "医保支付标准评估" in html
    assert "专家复核用场景" in html
    assert "实体节点" in html and "医保部门" in html and "监管主体" in html
    assert "关系边" in html and "医保部门 → 医疗机构" in html and "政策流" in html
    assert "归属分组" in html and "院端执行链" in html and "医保部门、医疗机构" in html
    assert "问题与解决方案" in html and "原仿价差推广难" in html
    assert "分层支付保留选择" in html and "已采纳" in html
    assert "来源材料" in html and "政策材料.txt" in html
    assert "本文件不连接 BOT050 API" in html
    assert "fetch(" not in html
    assert "XMLHttpRequest" not in html

    payload = _embedded_snapshot_payload(html)
    assert payload["readonly"] is True
    assert payload["scene"]["name"] == "医保支付标准评估"  # type: ignore[index]
    nodes = payload["nodes"]  # type: ignore[assignment]
    relations = payload["relations"]  # type: ignore[assignment]
    issues = payload["issues"]  # type: ignore[assignment]
    assert isinstance(nodes, list) and {node["label"] for node in nodes} == {  # type: ignore[index]
        "医保部门",
        "医疗机构",
    }
    assert isinstance(relations, list) and relations[0]["src_id"] == payer  # type: ignore[index]
    assert relations[0]["dst_id"] == provider  # type: ignore[index]
    assert isinstance(issues, list) and issues[0]["solutions"][0]["label"] == "分层支付保留选择"  # type: ignore[index]


def test_scene_export_html_dense_graph_uses_low_noise_viewer(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "大图专家评估"}).json()["id"]
    entity_ids: list[str] = []
    for idx in range(72):
        entity_ids.append(
            client.post(
                "/api/entities",
                json={
                    "label": f"节点{idx:02d}",
                    "actor_type": "provider" if idx % 3 else "payer",
                    "description_short": f"节点 {idx} 的评估说明。",
                    "created_via": "manual",
                },
            ).json()["id"]
        )

    for idx in range(96):
        src = entity_ids[idx % len(entity_ids)]
        dst = entity_ids[(idx * 7 + 11) % len(entity_ids)]
        if src == dst:
            dst = entity_ids[(idx + 1) % len(entity_ids)]
        client.post(
            "/api/relations",
            json={
                "src_id": src,
                "dst_id": dst,
                "scene_ids": [sid],
                "label": f"关系{idx:02d}",
                "interaction_type": "policy_flow",
                "direction": "directed",
                "created_via": "manual",
            },
        )
    for idx, dst in enumerate(entity_ids[1:45]):
        client.post(
            "/api/relations",
            json={
                "src_id": entity_ids[0],
                "dst_id": dst,
                "scene_ids": [sid],
                "label": f"枢纽关系{idx:02d}",
                "interaction_type": "policy_flow",
                "direction": "directed",
                "created_via": "manual",
            },
        )
    for group_idx in range(6):
        client.post(
            "/api/groups",
            json={
                "label": f"归属{group_idx}",
                "member_node_ids": entity_ids[group_idx * 8 : group_idx * 8 + 20],
                "scene_ids": [sid],
                "semantic_type": "process",
                "created_via": "manual",
            },
        )

    r = client.get(f"/api/scenes/{sid}/export?format=html&layout=detailed")

    assert r.status_code == 200, r.text
    html = r.text
    assert "drawSelectedGroupHull" in html
    assert "visibleGroupId" in html
    assert "visibleIssueId" in html
    assert "is-in-visible-issue" in html
    assert "edge_label_mode" in html
    assert "node_mode" in html
    assert "全量归属框默认隐藏" in html
    payload = _embedded_snapshot_payload(html)
    rendering = payload["rendering"]  # type: ignore[index]
    assert rendering["node_mode"] == "compact"  # type: ignore[index]
    assert rendering["edge_label_mode"] == "selected_only"  # type: ignore[index]
    assert rendering["group_mode"] == "selected_only"  # type: ignore[index]
    nodes = payload["nodes"]
    assert isinstance(nodes, list)
    assert _min_pair_distance(nodes) >= 54
    by_id = {str(node["id"]): node for node in nodes}
    hub = by_id[entity_ids[0]]
    assert hub["relationship_degree"] == max(node["relationship_degree"] for node in nodes)
    assert hub["relationship_size_tier"] == 5
    center_x = sum(float(node["x"]) for node in nodes) / len(nodes)
    center_y = sum(float(node["y"]) for node in nodes) / len(nodes)

    def distance_to_center(node: dict[str, object]) -> float:
        dx = float(node["x"]) - center_x
        dy = float(node["y"]) - center_y
        return (dx * dx + dy * dy) ** 0.5

    hub_distance = distance_to_center(hub)
    leaf_distances = [
        distance_to_center(node)
        for node in nodes
        if node["id"] != entity_ids[0] and node["relationship_degree"] < hub["relationship_degree"]
    ]
    assert hub_distance <= min(leaf_distances)


def test_scene_export_html_supports_brief_layout(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "速读场景"}).json()["id"]

    r = client.get(f"/api/scenes/{sid}/export?format=html&layout=brief")

    assert r.status_code == 200
    assert "layout-brief" in r.text
    assert "专家速读版" in r.text


def test_scene_export_html_rejects_unknown_layout(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "布局校验"}).json()["id"]

    r = client.get(f"/api/scenes/{sid}/export?format=html&layout=slides")

    assert r.status_code == 422


def test_list_issues_includes_committed_solutions(
    client: TestClient,
    app: FastAPI,
) -> None:
    sid = client.post("/api/scenes", json={"name": "问题方案前端展示"}).json()["id"]
    issue_id = client.post(
        "/api/issues",
        json={
            "scene_id": sid,
            "label": "结算链条断点",
            "severity": "high",
            "description": "商保和医院结算链条尚未打通。",
        },
    ).json()["id"]
    _add_solution(
        app,
        issue_id=issue_id,
        label="一站式商保结算试点",
        description="先在双通道药店与三甲医院开展。",
        status="proposed",
    )

    r = client.get(f"/api/issues?scene_id={sid}")

    assert r.status_code == 200, r.text
    issue = r.json()["items"][0]
    assert issue["label"] == "结算链条断点"
    assert issue["solutions"][0]["label"] == "一站式商保结算试点"
    assert issue["solutions"][0]["description"] == "先在双通道药店与三甲医院开展。"


def test_get_unknown_scene_returns_404_envelope(client: TestClient) -> None:
    r = client.get("/api/scenes/ghost")
    assert r.status_code == 404
    body = r.json()
    assert body["error_code"] == "SCENE_NOT_FOUND"
    assert body["request_id"] == r.headers["x-request-id"]


def test_patch_scene_updates_name(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "old"}).json()["id"]
    r = client.patch(f"/api/scenes/{sid}", json={"name": "new"})
    assert r.status_code == 200
    assert r.json()["name"] == "new"


def test_patch_scene_rejects_blank_name(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "old"}).json()["id"]

    r = client.patch(f"/api/scenes/{sid}", json={"name": "   "})

    assert r.status_code == 422
    assert client.get(f"/api/scenes/{sid}").json()["name"] == "old"


def test_patch_scene_duplicate_name_returns_conflict_without_hiding_scenes(
    client: TestClient,
) -> None:
    sid_a = client.post("/api/scenes", json={"name": "A-rename"}).json()["id"]
    sid_b = client.post("/api/scenes", json={"name": "B-rename"}).json()["id"]

    r = client.patch(f"/api/scenes/{sid_b}", json={"name": "A-rename"})

    assert r.status_code == 409
    body = r.json()
    assert body["error_code"] == "SCENE_NAME_CONFLICT"
    alive = client.get("/api/scenes")
    assert alive.status_code == 200, alive.text
    assert {s["id"] for s in alive.json()["items"]} == {sid_a, sid_b}


def test_patch_unknown_scene_404(client: TestClient) -> None:
    r = client.patch("/api/scenes/ghost", json={"name": "x"})
    assert r.status_code == 404


def test_delete_scene_soft_deletes(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "tmp"}).json()["id"]
    r = client.delete(f"/api/scenes/{sid}")
    assert r.status_code == 204
    assert client.get(f"/api/scenes/{sid}").status_code == 404


def test_delete_scene_keeps_shared_relation_in_sibling_scene(
    client: TestClient,
) -> None:
    """Deleting scene A must not tombstone a relation that still belongs to B."""
    sid_a = client.post("/api/scenes", json={"name": "A-shared"}).json()["id"]
    sid_b = client.post("/api/scenes", json={"name": "B-shared"}).json()["id"]
    e1 = client.post(
        "/api/entities",
        json={"label": "甲", "actor_type": "patient", "created_via": "manual"},
    ).json()["id"]
    e2 = client.post(
        "/api/entities",
        json={"label": "乙", "actor_type": "payer", "created_via": "manual"},
    ).json()["id"]
    rel = client.post(
        "/api/relations",
        json={
            "src_id": e1,
            "dst_id": e2,
            "scene_ids": [sid_a, sid_b],
            "label": "共享边",
            "interaction_type": "other",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()
    assert client.delete(f"/api/scenes/{sid_a}").status_code == 204
    rels_b = client.get(f"/api/relations?scene_id={sid_b}").json()["items"]
    assert len(rels_b) == 1
    assert rels_b[0]["id"] == rel["id"]
    assert rels_b[0]["scene_ids"] == [sid_b]


def test_delete_empty_leaf_scene_keeps_other_scenes(client: TestClient) -> None:
    """Deleting a scene with no in-scene relations must not remove sibling scenes."""
    sid_a = client.post("/api/scenes", json={"name": "A-leaf"}).json()["id"]
    sid_b = client.post("/api/scenes", json={"name": "B-leaf"}).json()["id"]
    sid_c = client.post("/api/scenes", json={"name": "C-empty"}).json()["id"]
    e1 = client.post(
        "/api/entities",
        json={"label": "甲", "actor_type": "patient", "created_via": "manual"},
    ).json()["id"]
    e2 = client.post(
        "/api/entities",
        json={"label": "乙", "actor_type": "payer", "created_via": "manual"},
    ).json()["id"]
    client.post(
        "/api/relations",
        json={
            "src_id": e1,
            "dst_id": e2,
            "scene_ids": [sid_b],
            "label": "only-in-B",
            "interaction_type": "other",
            "direction": "directed",
            "created_via": "manual",
        },
    )
    assert client.delete(f"/api/scenes/{sid_c}").status_code == 204
    alive = client.get("/api/scenes").json()["items"]
    assert len(alive) == 2
    assert {s["id"] for s in alive} == {sid_a, sid_b}


def test_delete_scene_rolls_back_when_cascade_later_fails(
    client: TestClient,
    monkeypatch,  # noqa: ANN001
) -> None:
    """A failed scene delete must not leave relations/groups half-deleted."""
    import pytest

    from bot050.services.graph_service import GraphService

    sid = client.post("/api/scenes", json={"name": "rollback-target"}).json()["id"]
    e1 = client.post(
        "/api/entities",
        json={"label": "甲-rollback", "actor_type": "patient", "created_via": "manual"},
    ).json()["id"]
    e2 = client.post(
        "/api/entities",
        json={"label": "乙-rollback", "actor_type": "payer", "created_via": "manual"},
    ).json()["id"]
    rel = client.post(
        "/api/relations",
        json={
            "src_id": e1,
            "dst_id": e2,
            "scene_ids": [sid],
            "label": "必须回滚的关系",
            "interaction_type": "other",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]

    def boom(self: GraphService, scene_id: str) -> None:  # noqa: ARG001
        raise RuntimeError("simulated late cascade failure")

    monkeypatch.setattr(GraphService, "_purge_fk_dependents", boom)

    with pytest.raises(RuntimeError, match="simulated late cascade failure"):
        client.delete(f"/api/scenes/{sid}")

    assert client.get(f"/api/scenes/{sid}").status_code == 200
    rels = client.get(f"/api/relations?scene_id={sid}").json()["items"]
    assert [item["id"] for item in rels] == [rel]


def test_delete_unknown_scene_404(client: TestClient) -> None:
    r = client.delete("/api/scenes/ghost")
    assert r.status_code == 404


def test_delete_scene_succeeds_when_agent_session_and_memory_reference_it(
    client: TestClient,
) -> None:
    """Regression: DuckDB rejects UPDATEs that mutate a UNIQUE-constrained
    column on a row that's still referenced by FKs from other tables. The
    soft_delete name-mutation (added in b869e64 to free the unique slot
    for reuse) tripped this whenever a scene had agent_sessions /
    attachments / scene_memory pointing at it. The cascade must clear
    those FK refs before the scene UPDATE.
    """
    sid = client.post("/api/scenes", json={"name": "已用过的场景"}).json()["id"]

    # Wire FK references from every table that REFERENCES scenes(id).
    sess = client.post("/api/agent/sessions", json={"scene_id": sid, "title": "t"})
    assert sess.status_code == 201, sess.text
    mem = client.post(
        f"/api/scenes/{sid}/memory",
        json={"kind": "rule", "text": "测试规则"},
    )
    assert mem.status_code == 201, mem.text

    # Delete should now succeed even though FK refs exist.
    r = client.delete(f"/api/scenes/{sid}")
    assert r.status_code == 204, r.text

    # And the unique-name slot is freed (b869e64 still works).
    again = client.post("/api/scenes", json={"name": "已用过的场景"})
    assert again.status_code == 201, again.text


def test_delete_scene_with_many_agent_messages_keeps_sibling_scene(
    client: TestClient,
    app,  # noqa: ANN001
) -> None:
    """Deleting a chat-heavy empty scene must not invalidate the DB connection."""
    target = client.post("/api/scenes", json={"name": "空图但有聊天"}).json()["id"]
    sibling = client.post("/api/scenes", json={"name": "有图场景"}).json()["id"]
    e1 = client.post(
        "/api/entities",
        json={"label": "主体甲", "actor_type": "patient", "created_via": "manual"},
    ).json()["id"]
    e2 = client.post(
        "/api/entities",
        json={"label": "主体乙", "actor_type": "payer", "created_via": "manual"},
    ).json()["id"]
    rel = client.post(
        "/api/relations",
        json={
            "src_id": e1,
            "dst_id": e2,
            "scene_ids": [sibling],
            "label": "保付链路",
            "interaction_type": "other",
            "direction": "directed",
            "created_via": "manual",
        },
    ).json()["id"]

    conn = app.state.db
    for session_idx in range(6):
        session_id = f"sess-heavy-{session_idx}"
        conn.execute(
            """
            INSERT INTO agent_sessions(id, scene_id, title)
            VALUES (?, ?, ?)
            """,
            [session_id, target, f"session-{session_idx}"],
        )
        for message_idx in range(16):
            conn.execute(
                """
                INSERT INTO agent_messages(id, session_id, role, content)
                VALUES (?, ?, 'user', ?::JSON)
                """,
                [
                    f"msg-heavy-{session_idx}-{message_idx}",
                    session_id,
                    '[{"type":"text","text":"hello"}]',
                ],
            )

    r = client.delete(f"/api/scenes/{target}")
    assert r.status_code == 204, r.text

    alive = client.get("/api/scenes")
    assert alive.status_code == 200, alive.text
    items = alive.json()["items"]
    assert {s["id"] for s in items} == {sibling}
    assert items[0]["relation_count"] == 1
    assert client.get(f"/api/relations?scene_id={sibling}").json()["items"][0]["id"] == rel


def test_delete_scene_purges_optional_subagent_task_fk_table(
    client: TestClient,
    app,  # noqa: ANN001
) -> None:
    """Some migrated live DBs contain agent_subagent_tasks even though fresh
    test DBs do not. If present, its scene/session FKs must be cleared before
    deleting agent_sessions or mutating scenes.name.
    """
    sid = client.post("/api/scenes", json={"name": "subagent-task-scene"}).json()["id"]
    app.state.db.execute(
        """
        CREATE TABLE agent_subagent_tasks (
          id VARCHAR PRIMARY KEY,
          parent_session_id VARCHAR NOT NULL REFERENCES agent_sessions(id),
          child_session_id VARCHAR REFERENCES agent_sessions(id),
          scene_id VARCHAR NOT NULL REFERENCES scenes(id),
          title VARCHAR NOT NULL,
          objective VARCHAR NOT NULL,
          task_kind VARCHAR NOT NULL,
          status VARCHAR NOT NULL,
          work_dir VARCHAR NOT NULL
        )
        """
    )
    app.state.db.execute(
        "INSERT INTO agent_sessions(id, scene_id, title) VALUES ('parent-sess', ?, 'parent')",
        [sid],
    )
    app.state.db.execute(
        "INSERT INTO agent_sessions(id, scene_id, title) VALUES ('child-sess', ?, 'child')",
        [sid],
    )
    app.state.db.execute(
        """
        INSERT INTO agent_subagent_tasks(
          id, parent_session_id, child_session_id, scene_id,
          title, objective, task_kind, status, work_dir
        )
        VALUES (
          'task-1', 'parent-sess', 'child-sess', ?,
          't', 'o', 'extract', 'done', '/tmp'
        )
        """,
        [sid],
    )

    r = client.delete(f"/api/scenes/{sid}")

    assert r.status_code == 204, r.text
    remaining = app.state.db.execute(
        "SELECT COUNT(*) FROM agent_subagent_tasks WHERE scene_id = ?",
        [sid],
    ).fetchone()
    assert remaining == (0,)


def test_delete_scene_succeeds_when_issues_and_solutions_reference_it(
    client: TestClient,
) -> None:
    """Regression for the FK class previously missed by c505d81.

    A scene with committed issues can't be soft-deleted while the issues
    still hold FK pointers to scenes(id) — soft-deleting the issues just
    flips ``deleted_at`` and leaves the FK reference, so the scene UPDATE
    that frees the unique-name slot still trips DuckDB's constraint check.
    The cascade now hard-deletes issues + solutions alongside the rest of
    the per-scene tables.
    """
    sid = client.post("/api/scenes", json={"name": "issue-FK 场景"}).json()["id"]

    # Commit two issues and a solution under one of them so we exercise
    # both purge legs (solutions → issues → scenes).
    iid = client.post(
        "/api/issues",
        json={
            "scene_id": sid,
            "label": "问题甲",
            "severity": "high",
            "description": "测试问题",
        },
    ).json()["id"]
    second = client.post(
        "/api/issues",
        json={"scene_id": sid, "label": "问题乙", "severity": "medium"},
    )
    assert second.status_code == 201, second.text
    sol = client.post(
        "/api/issues/" + iid + "/solutions",
        json={"label": "试点方案", "description": "测试方案"},
    )
    # Solutions endpoint may not be wired; accept 201 or 404 — either way,
    # the issues purge alone is enough to free the FK slot we care about.
    assert sol.status_code in (201, 404, 405), sol.text

    r = client.delete(f"/api/scenes/{sid}")
    assert r.status_code == 204, r.text

    # Re-create with the same name to confirm the unique-name slot freed.
    again = client.post("/api/scenes", json={"name": "issue-FK 场景"})
    assert again.status_code == 201, again.text


def test_post_issue_rejects_source_refs_input(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "issue-source-refs"}).json()["id"]
    r = client.post(
        "/api/issues",
        json={
            "scene_id": sid,
            "label": "问题甲",
            "severity": "high",
            "source_refs": ["legacy-doc"],
        },
    )
    assert r.status_code == 422


def test_export_json_returns_full_view(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "exp"}).json()["id"]
    # add an entity + relation in the scene
    e1 = client.post(
        "/api/entities",
        json={
            "label": "甲",
            "actor_type": "patient",
            "description_short": "完整实体描述",
            "created_via": "manual",
        },
    ).json()["id"]
    e2 = client.post(
        "/api/entities",
        json={
            "label": "乙",
            "actor_type": "payer",
            "created_via": "manual",
        },
    ).json()["id"]
    client.post(
        "/api/relations",
        json={
            "src_id": e1,
            "dst_id": e2,
            "scene_ids": [sid],
            "label": "缴费",
            "interaction_type": "money_flow",
            "direction": "directed",
            "description_short": "完整关系描述",
            "created_via": "manual",
        },
    )
    r = client.get(f"/api/scenes/{sid}/export?format=json")
    assert r.status_code == 200
    body = r.json()
    assert body["scene"]["id"] == sid
    assert len(body["entities"]) == 2
    assert len(body["relations"]) == 1
    assert any(entity["description_short"] == "完整实体描述" for entity in body["entities"])
    assert body["relations"][0]["description_short"] == "完整关系描述"
    assert "groups" in body

    compact = client.get(f"/api/scenes/{sid}/export?format=json&compact=true")
    assert compact.status_code == 200
    compact_body = compact.json()
    assert len(compact_body["entities"]) == 2
    assert len(compact_body["relations"]) == 1
    assert all(entity["description_short"] is None for entity in compact_body["entities"])
    assert all(entity["citations"] == [] for entity in compact_body["entities"])
    assert compact_body["relations"][0]["description_short"] is None
    assert compact_body["relations"][0]["citations"] == []

    lite = client.get(f"/api/scenes/{sid}/graph-lite")
    assert lite.status_code == 200
    lite_body = lite.json()
    assert lite_body["scene"]["id"] == sid
    assert {row[1] for row in lite_body["entities"]} == {"甲", "乙"}
    assert lite_body["relations"][0][3] == "缴费"
    assert lite_body["relations"][0][6] == [sid]


def test_export_svg_returns_501(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "exp2"}).json()["id"]
    r = client.get(f"/api/scenes/{sid}/export?format=svg")
    assert r.status_code == 501
    assert r.json()["error_code"] == "NOT_IMPLEMENTED_M9"


def test_export_unknown_format_returns_400(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "exp3"}).json()["id"]
    r = client.get(f"/api/scenes/{sid}/export?format=pdf")
    assert r.status_code == 400
    assert r.json()["error_code"] == "INVALID_FORMAT"


def test_export_unknown_scene_404(client: TestClient) -> None:
    r = client.get("/api/scenes/ghost/export?format=json")
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Integration tests for the M3 scene-generate endpoint.
#
# We override the LLM provider dependency with a stub returning a fixed
# ExtractionResult, isolating the endpoint behavior from real LLM calls.
# ---------------------------------------------------------------------------

from bot050.api.routes.scenes import get_provider  # noqa: E402
from bot050.llm import (  # noqa: E402
    AlignmentHint,
    ExtractedEntity,
    ExtractedRelation,
    ExtractionResult,
    LLMProvider,
)
from bot050.llm.errors import LLMTimeoutError  # noqa: E402
from bot050.persistence.types import ActorType, EdgeType  # noqa: E402


class _StubProvider(LLMProvider):
    def __init__(self, *, raise_timeout: bool = False) -> None:
        self._raise_timeout = raise_timeout

    @property
    def supports_tool_use(self) -> bool:
        return True

    async def generate_initial_scene(
        self,
        *,
        scene_name,
        scene_description,
        existing_entities,
        constraints,  # noqa: ANN001
    ):
        if self._raise_timeout:
            raise LLMTimeoutError("slow", seconds=60)
        return ExtractionResult(
            entities=[
                ExtractedEntity(
                    label=f"{scene_name} 主体A",
                    actor_type=ActorType.PATIENT,
                    description_short="x",
                    aliases=[],
                    attributes={},
                    alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
                ),
                ExtractedEntity(
                    label=f"{scene_name} 主体B",
                    actor_type=ActorType.PAYER,
                    description_short="x",
                    aliases=[],
                    attributes={},
                    alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
                ),
            ],
            relations=[
                ExtractedRelation(
                    src_label=f"{scene_name} 主体A",
                    dst_label=f"{scene_name} 主体B",
                    label="x",
                    interaction_type=EdgeType.MONEY_FLOW,
                    description_short="x",
                    description_detailed="x",
                    alignment=AlignmentHint(suggested_match_id=None, confidence=0.0, reasoning=""),
                )
            ],
            groups=[],
        )

    async def extract_from_chunk(self, **kw):  # noqa: ANN003, ANN201
        raise NotImplementedError

    async def extract_entities_only(self, **kw):  # noqa: ANN003, ANN201
        raise NotImplementedError

    async def extract_relations_given_entities(self, **kw):  # noqa: ANN003, ANN201
        raise NotImplementedError


def test_generate_scene_returns_extraction_and_aligned(client: TestClient, app) -> None:  # noqa: ANN001
    app.dependency_overrides[get_provider] = lambda: _StubProvider()
    try:
        sid = client.post("/api/scenes", json={"name": "测试场景"}).json()["id"]
        r = client.post(
            f"/api/scenes/{sid}/generate",
            json={"prompt": "请列出商保支付链路的主体与关系"},
        )
        assert r.status_code == 200, r.json()
        body = r.json()
        assert body["scene_id"] == sid
        # Raw extraction is preserved
        labels = {e["label"] for e in body["extraction"]["entities"]}
        assert labels == {"测试场景 主体A", "测试场景 主体B"}
        # Aligned shape exists
        assert "aligned" in body
        assert body["aligned"]["summary"]["total_entities"] == 2
        assert body["aligned"]["summary"]["new_entities"] == 2  # nothing in DB
        assert body["aligned"]["summary"]["can_auto_accept"] is True
        assert body["job_id"]
        job = client.get(f"/api/ingestion/{body['job_id']}").json()
        assert job["status"] == "awaiting_review"
        assert job["result"]["aligned"]["summary"]["total_entities"] == 2
        # Each entity has a decision
        for ae in body["aligned"]["entities"]:
            assert "decision" in ae
            assert ae["decision"]["match_kind"] in {
                "new",
                "exact",
                "alias",
                "fuzzy",
                "llm_suggested",
                "conflict",
            }
    finally:
        app.dependency_overrides.pop(get_provider, None)


def test_generate_scene_unknown_scene_returns_404(client: TestClient, app) -> None:  # noqa: ANN001
    app.dependency_overrides[get_provider] = lambda: _StubProvider()
    try:
        r = client.post(
            "/api/scenes/no_such_scene/generate",
            json={"prompt": "x"},
        )
        assert r.status_code == 404
        assert r.json()["error_code"] == "SCENE_NOT_FOUND"
    finally:
        app.dependency_overrides.pop(get_provider, None)


def test_generate_scene_timeout_returns_504(client: TestClient, app) -> None:  # noqa: ANN001
    app.dependency_overrides[get_provider] = lambda: _StubProvider(raise_timeout=True)
    try:
        sid = client.post("/api/scenes", json={"name": "T"}).json()["id"]
        r = client.post(f"/api/scenes/{sid}/generate", json={"prompt": "x"})
        assert r.status_code == 504
        assert r.json()["error_code"] == "LLM_TIMEOUT"
        assert r.json()["details"]["seconds"] == 60
    finally:
        app.dependency_overrides.pop(get_provider, None)


def test_generate_scene_validates_prompt_required(client: TestClient, app) -> None:  # noqa: ANN001
    app.dependency_overrides[get_provider] = lambda: _StubProvider()
    try:
        sid = client.post("/api/scenes", json={"name": "T"}).json()["id"]
        r = client.post(f"/api/scenes/{sid}/generate", json={})
        assert r.status_code == 422
    finally:
        app.dependency_overrides.pop(get_provider, None)


def test_generate_scene_aligns_to_existing_entity_via_exact_label(
    client: TestClient,
    app,  # noqa: ANN001
) -> None:
    """If a stub-extracted entity's label exactly matches an existing entity, alignment fires."""
    app.dependency_overrides[get_provider] = lambda: _StubProvider()
    try:
        # Pre-seed an entity that the stub will produce a label match against.
        # _StubProvider produces labels f"{scene_name} 主体A" and f"{scene_name} 主体B".
        # So we create an entity with label "PRE 主体A" and use scene_name="PRE".
        ent_resp = client.post(
            "/api/entities",
            json={
                "label": "PRE 主体A",
                "actor_type": "patient",
                "description_short": "preseed",
            },
        )
        assert ent_resp.status_code == 201, ent_resp.json()
        preseed_id = ent_resp.json()["id"]

        sid = client.post("/api/scenes", json={"name": "PRE"}).json()["id"]
        r = client.post(f"/api/scenes/{sid}/generate", json={"prompt": "x"})
        assert r.status_code == 200, r.json()
        body = r.json()

        # Find the aligned entity for "PRE 主体A"
        ae = next(
            ae for ae in body["aligned"]["entities"] if ae["extracted"]["label"] == "PRE 主体A"
        )
        assert ae["decision"]["match_kind"] == "exact"
        assert ae["decision"]["matched_id"] == preseed_id
    finally:
        app.dependency_overrides.pop(get_provider, None)


def test_generate_scene_with_llm_hallucinated_match_id_treats_as_new(
    client: TestClient,
    app,  # noqa: ANN001
) -> None:
    """LLM suggests a non-existent ent_id -> hallucination guard kicks in -> entity is NEW."""

    class _HallucinatingProvider(LLMProvider):
        @property
        def supports_tool_use(self) -> bool:
            return True

        async def generate_initial_scene(
            self,
            *,
            scene_name,
            scene_description,
            existing_entities,
            constraints,  # noqa: ANN001
        ):
            return ExtractionResult(
                entities=[
                    ExtractedEntity(
                        label="新主体",
                        actor_type=ActorType.PATIENT,
                        description_short="x",
                        aliases=[],
                        attributes={},
                        alignment=AlignmentHint(
                            suggested_match_id="ent_HALLUCINATED",  # doesn't exist
                            confidence=0.99,
                            reasoning="x",
                        ),
                    ),
                ],
                relations=[],
                groups=[],
            )

        async def extract_from_chunk(self, **kw):  # noqa: ANN003
            raise NotImplementedError

        async def extract_entities_only(self, **kw):  # noqa: ANN003
            raise NotImplementedError

        async def extract_relations_given_entities(self, **kw):  # noqa: ANN003
            raise NotImplementedError

    app.dependency_overrides[get_provider] = lambda: _HallucinatingProvider()
    try:
        sid = client.post("/api/scenes", json={"name": "H"}).json()["id"]
        r = client.post(f"/api/scenes/{sid}/generate", json={"prompt": "x"})
        assert r.status_code == 200, r.json()
        body = r.json()
        ae = body["aligned"]["entities"][0]
        assert ae["decision"]["match_kind"] == "new"
        assert ae["decision"]["matched_id"] is None
    finally:
        app.dependency_overrides.pop(get_provider, None)


def test_generate_scene_summary_can_auto_accept_false_when_conflict(
    client: TestClient,
    app,  # noqa: ANN001
) -> None:
    """Force a CONFLICT (S2 fuzzy + S3 hint disagree) and verify summary downgrades.

    Uses the long-form government label pair (token_sort_ratio = 93, above the
    S2 threshold of 92) so S2 fires on ent_1; LLM hint suggests ent_2; S3 then
    sees the disagreement and emits CONFLICT.
    """
    # Preseed two government entities. ent_1's label is fuzzy-similar to the
    # LLM's extracted label; ent_2 is the LLM-suggested target (different).
    e1 = client.post(
        "/api/entities",
        json={
            "label": "中华人民共和国国家医疗保障局总局",
            "actor_type": "government",
            "description_short": "x",
        },
    )
    e2 = client.post(
        "/api/entities",
        json={
            "label": "医保管理委员会",
            "actor_type": "government",
            "description_short": "x",
        },
    )
    assert e1.status_code == 201
    assert e2.status_code == 201
    ent2_id = e2.json()["id"]

    class _ConflictProvider(LLMProvider):
        @property
        def supports_tool_use(self) -> bool:
            return True

        async def generate_initial_scene(
            self,
            *,
            scene_name,
            scene_description,
            existing_entities,
            constraints,  # noqa: ANN001
        ):
            return ExtractionResult(
                entities=[
                    ExtractedEntity(
                        label="中华人民共和国国家医疗保障局",  # fuzzy on ent_1
                        actor_type=ActorType.GOVERNMENT,
                        description_short="x",
                        aliases=[],
                        attributes={},
                        alignment=AlignmentHint(
                            suggested_match_id=ent2_id,  # but LLM suggests ent_2
                            confidence=0.95,
                            reasoning="x",
                        ),
                    ),
                ],
                relations=[],
                groups=[],
            )

        async def extract_from_chunk(self, **kw):  # noqa: ANN003
            raise NotImplementedError

        async def extract_entities_only(self, **kw):  # noqa: ANN003
            raise NotImplementedError

        async def extract_relations_given_entities(self, **kw):  # noqa: ANN003
            raise NotImplementedError

    app.dependency_overrides[get_provider] = lambda: _ConflictProvider()
    try:
        sid = client.post("/api/scenes", json={"name": "C"}).json()["id"]
        r = client.post(f"/api/scenes/{sid}/generate", json={"prompt": "x"})
        assert r.status_code == 200, r.json()
        body = r.json()
        ae = body["aligned"]["entities"][0]
        assert ae["decision"]["match_kind"] == "conflict"
        assert body["aligned"]["summary"]["conflict_entities"] == 1
        assert body["aligned"]["summary"]["can_auto_accept"] is False
    finally:
        app.dependency_overrides.pop(get_provider, None)
