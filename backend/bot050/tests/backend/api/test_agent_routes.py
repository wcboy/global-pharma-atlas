"""/api/agent route tests — sessions CRUD + 404 paths.

The /turn SSE endpoint is exercised via runner tests at the runner
layer; here we verify the request-validation and 404 paths only.

Commit/discard endpoints are exercised end-to-end (no LLM): seed a
scene + entities directly, simulate the agent by calling write tools
in-process to populate drafts, then hit the route.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from bot050.agents.tools.registry import ToolContext
from bot050.agents.tools.write import (
    _add_entity,
    _add_relation,
    _AddEntityInput,
    _AddRelationInput,
    _delete_entity,
    _DeleteEntityInput,
    _update_entity,
    _UpdateEntityInput,
)
from bot050.persistence.db import connect
from bot050.persistence.ids import new_id
from bot050.persistence.models import AgentSession, Citation, EvidenceFact
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.evidence_facts import EvidenceFactsRepo
from bot050.persistence.types import CreatedVia

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from fastapi import FastAPI
    from fastapi.testclient import TestClient


def test_create_session_requires_existing_scene(client: TestClient) -> None:
    r = client.post("/api/agent/sessions", json={"scene_id": "ghost"})
    assert r.status_code == 404
    assert r.json()["error_code"] == "SCENE_NOT_FOUND"


def test_create_session_returns_id(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    r = client.post(
        "/api/agent/sessions",
        json={"scene_id": sid, "title": "我的会话"},
    )
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["scene_id"] == sid
    assert body["title"] == "我的会话"
    assert body["settings"] == {}


def test_get_session_returns_history(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    session_id = client.post("/api/agent/sessions", json={"scene_id": sid}).json()["id"]
    r = client.get(f"/api/agent/sessions/{session_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["session"]["id"] == session_id
    assert body["messages"] == []


def test_get_unknown_session_returns_404(client: TestClient) -> None:
    r = client.get("/api/agent/sessions/ghost")
    assert r.status_code == 404
    assert r.json()["error_code"] == "AGENT_SESSION_NOT_FOUND"


def test_list_sessions_by_scene(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    client.post("/api/agent/sessions", json={"scene_id": sid, "title": "A"})
    client.post("/api/agent/sessions", json={"scene_id": sid, "title": "B"})
    r = client.get(f"/api/agent/sessions?scene_id={sid}")
    assert r.status_code == 200
    titles = {s["title"] for s in r.json()}
    assert titles == {"A", "B"}


def test_turn_against_unknown_session_returns_404(client: TestClient, app: FastAPI) -> None:
    """The /turn endpoint validates session before invoking the agent
    client (so the 404 path doesn't depend on LLM env vars being set)."""
    r = client.post("/api/agent/sessions/ghost/turn", json={"text": "hi"})
    assert r.status_code == 404
    assert r.json()["error_code"] == "AGENT_SESSION_NOT_FOUND"


def test_turn_validates_request_body(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    session_id = client.post("/api/agent/sessions", json={"scene_id": sid}).json()["id"]
    # Empty text fails min_length validation.
    r = client.post(f"/api/agent/sessions/{session_id}/turn", json={"text": ""})
    assert r.status_code == 422


def test_codex_extract_against_unknown_session_returns_404(client: TestClient) -> None:
    r = client.post(
        "/api/agent/sessions/ghost/codex-extract",
        json={"attachment_ids": ["att_1"]},
    )
    assert r.status_code == 404
    assert r.json()["error_code"] == "AGENT_SESSION_NOT_FOUND"


def test_codex_extract_validates_attachment_ids(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    session_id = client.post("/api/agent/sessions", json={"scene_id": sid}).json()["id"]
    r = client.post(
        f"/api/agent/sessions/{session_id}/codex-extract",
        json={"attachment_ids": []},
    )
    assert r.status_code == 422


def test_codex_fact_extract_against_unknown_session_returns_404(client: TestClient) -> None:
    r = client.post(
        "/api/agent/sessions/ghost/codex-fact-extract",
        json={"attachment_ids": ["att_1"]},
    )
    assert r.status_code == 404
    assert r.json()["error_code"] == "AGENT_SESSION_NOT_FOUND"


def test_codex_fact_extract_validates_attachment_ids(client: TestClient) -> None:
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    session_id = client.post("/api/agent/sessions", json={"scene_id": sid}).json()["id"]
    r = client.post(
        f"/api/agent/sessions/{session_id}/codex-fact-extract",
        json={"attachment_ids": []},
    )
    assert r.status_code == 422


def test_codex_extract_forwards_requested_provider_and_model(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    async def fake_events(**kwargs: object):
        captured.update(kwargs)
        yield {"type": "done", "summary": "ok", "progress": 100}

    monkeypatch.setattr("bot050.api.routes.agent.run_codex_extraction_events", fake_events)
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    session_id = client.post("/api/agent/sessions", json={"scene_id": sid}).json()["id"]

    r = client.post(
        f"/api/agent/sessions/{session_id}/codex-extract",
        json={"attachment_ids": ["att_1"], "provider": "mimo", "model": "mimo-v2.5-pro"},
    )

    assert r.status_code == 200
    assert captured["provider"] == "mimo"
    assert captured["model"] == "mimo-v2.5-pro"


def test_codex_fact_extract_forwards_requested_provider_and_model(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    async def fake_events(**kwargs: object):
        captured.update(kwargs)
        yield {"type": "done", "summary": "ok", "progress": 100}

    monkeypatch.setattr("bot050.api.routes.agent.run_codex_fact_extraction_events", fake_events)
    sid = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    session_id = client.post("/api/agent/sessions", json={"scene_id": sid}).json()["id"]

    r = client.post(
        f"/api/agent/sessions/{session_id}/codex-fact-extract",
        json={"attachment_ids": ["att_1"], "provider": "mimo", "model": "mimo-v2.5-pro"},
    )

    assert r.status_code == 200
    assert captured["provider"] == "mimo"
    assert captured["model"] == "mimo-v2.5-pro"


def test_mimo_codex_extract_uses_api_json_job_not_codex_login(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from bot050.api.routes import agent

    captured: dict[str, object] = {}
    session = AgentSession(
        id="sess_api",
        scene_id="scene_api",
        created_at=datetime.now(tz=UTC),
        updated_at=datetime.now(tz=UTC),
    )

    async def fail_codex_login(*args: object, **kwargs: object) -> None:
        raise AssertionError("codex login must not be checked for API-backed extraction")

    async def fake_read_attachments(**kwargs: object) -> list[dict[str, object]]:
        return [
            {
                "id": "att_1",
                "filename": "a.txt",
                "mime_type": "text/plain",
                "kind": "text",
                "char_count": 4,
                "truncated": False,
                "text": "政策文本",
            }
        ]

    async def fake_scene_snapshot(**kwargs: object) -> dict[str, object]:
        return {"scene_id": "scene_api", "counts": {}, "entities": []}

    async def fake_api_job(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"summary": "无新增", "operations": [], "warnings": []}

    async def fake_replay(ctx: object, result: object) -> list[dict[str, object]]:
        captured["replayed"] = True
        return []

    class FakeMessagesRepo:
        def __init__(self, conn: object) -> None:
            self.conn = conn

        def insert(self, message: object) -> None:
            captured["message_inserted"] = True

    monkeypatch.setenv("BOT050_CODEX_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("BOT050_MIMO_API_KEY", "tp-test")
    monkeypatch.setattr(agent.codex_local, "check_codex_login", fail_codex_login)
    monkeypatch.setattr(agent, "_read_codex_attachments", fake_read_attachments)
    monkeypatch.setattr(agent, "_codex_scene_snapshot", fake_scene_snapshot)
    monkeypatch.setattr(agent, "build_system_prompt", lambda **kwargs: "system")
    monkeypatch.setattr(agent.api_json_job, "run_api_json_job", fake_api_job)
    monkeypatch.setattr(agent, "replay_codex_operations", fake_replay)
    monkeypatch.setattr(agent, "AgentMessagesRepo", FakeMessagesRepo)

    async def collect() -> list[dict[str, object]]:
        return [
            event
            async for event in agent.run_codex_extraction_events(
                conn=object(),
                session=session,
                attachment_ids=["att_1"],
                instructions="抽取",
                provider="mimo",
                model="mimo-v2.5-pro",
            )
        ]

    events = asyncio.run(collect())

    assert captured["replayed"] is True
    assert captured["message_inserted"] is True
    assert captured["settings"].provider == "mimo"
    assert captured["settings"].model == "mimo-v2.5-pro"
    assert [event.get("phase") for event in events if event.get("type") == "phase"] == [
        "preparing_context",
        "running_api_model",
        "validating_output",
    ]
    assert events[-1]["type"] == "done"


def test_mimo_codex_extract_drops_unanchored_api_operations(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from bot050.api.routes import agent

    captured: dict[str, object] = {}
    session = AgentSession(
        id="sess_api",
        scene_id="scene_api",
        created_at=datetime.now(tz=UTC),
        updated_at=datetime.now(tz=UTC),
    )

    async def fake_read_attachments(**kwargs: object) -> list[dict[str, object]]:
        return [
            {
                "id": "att_1",
                "filename": "a.txt",
                "mime_type": "text/plain",
                "kind": "text",
                "char_count": 20,
                "truncated": False,
                "text": "Source relative path: a.txt\n--- page 1 ---\n原文精确句子。",
            }
        ]

    async def fake_api_job(**kwargs: object) -> dict[str, object]:
        return {
            "summary": "尝试抽取 1 条关系",
            "operations": [
                {
                    "tool": "add_relation",
                    "input": {
                        "src": "A",
                        "dst": "B",
                        "label": "相关",
                        "interaction_type": "policy_flow",
                        "citations": [{"doc_id": "att_1", "snippet": "原文没有这一句。"}],
                    },
                }
            ],
            "warnings": [],
        }

    async def fake_scene_snapshot(**kwargs: object) -> dict[str, object]:
        return {"scene_id": "scene_api"}

    async def fake_replay(ctx: object, result: object) -> list[dict[str, object]]:
        captured["operation_count"] = len(result.operations)
        captured["warnings"] = result.warnings
        return []

    class FakeMessagesRepo:
        def __init__(self, conn: object) -> None:
            self.conn = conn

        def insert(self, message: object) -> None:
            pass

    monkeypatch.setenv("BOT050_CODEX_JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("BOT050_MIMO_API_KEY", "tp-test")
    monkeypatch.setattr(agent, "_read_codex_attachments", fake_read_attachments)
    monkeypatch.setattr(agent, "_codex_scene_snapshot", fake_scene_snapshot)
    monkeypatch.setattr(agent, "build_system_prompt", lambda **kwargs: "system")
    monkeypatch.setattr(agent.api_json_job, "run_api_json_job", fake_api_job)
    monkeypatch.setattr(agent, "replay_codex_operations", fake_replay)
    monkeypatch.setattr(agent, "AgentMessagesRepo", FakeMessagesRepo)

    async def collect() -> list[dict[str, object]]:
        return [
            event
            async for event in agent.run_codex_extraction_events(
                conn=object(),
                session=session,
                attachment_ids=["att_1"],
                instructions="抽取",
                provider="mimo",
                model="mimo-v2.5-pro",
            )
        ]

    events = asyncio.run(collect())

    assert captured["operation_count"] == 0
    assert "Skipped API operation with invalid citation anchors" in captured["warnings"][0]
    assert events[-1]["type"] == "done"


def test_list_agent_models_defaults_to_openai_and_hides_glm(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BOT050_AGENT_PROVIDER", "openai")
    monkeypatch.setenv("BOT050_AGENT_MODEL", "gpt-5.5")
    monkeypatch.setenv("BOT050_OPENAI_BASE_URL", "https://openai.example/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    r = client.get("/api/agent/models")
    assert r.status_code == 200
    options = r.json()["options"]
    providers = {o["provider"] for o in options}
    assert "glm" not in providers
    default = [o for o in options if o["is_default"]]
    assert default == [
        {
            "provider": "openai",
            "model": "gpt-5.5",
            "label": "GPT-5.5",
            "description": "OpenAI Responses API,1M 上下文,工具调用已验证",
            "is_default": True,
            "disabled": False,
            "disabled_reason": None,
        }
    ]


# ---------- Commit / Discard / Draft-counts -----------------------------------


def _seed_scene_with_two_entities(client: TestClient) -> tuple[str, str, str, str]:
    """Returns (scene_id, session_id, entity_a_id, entity_b_id)."""
    scene_id = client.post("/api/scenes", json={"name": "B7"}).json()["id"]
    session_id = client.post("/api/agent/sessions", json={"scene_id": scene_id}).json()["id"]
    a = client.post(
        "/api/entities",
        json={"label": "甲方", "actor_type": "payer"},
    ).json()
    b = client.post(
        "/api/entities",
        json={"label": "乙方", "actor_type": "provider"},
    ).json()
    return scene_id, session_id, a["id"], b["id"]


def _populate_drafts_via_tools(
    db_path: Path, scene_id: str, session_id: str, target_a_id: str
) -> None:
    """Drive the write tools directly against the same DB the API uses, so
    we exercise the real (insert+CoW+tombstone) plumbing instead of stubbing
    rows. Two pure-add entities, one update-on-committed (creates a
    replacement draft), one tombstone-on-committed."""
    conn = connect(db_path)
    ctx = ToolContext(conn=conn, scene_id=scene_id, session_id=session_id)
    try:

        async def _run() -> None:
            await _add_entity(ctx, _AddEntityInput(label="新增 1", actor_type="other"))
            await _add_entity(ctx, _AddEntityInput(label="新增 2", actor_type="other"))
            await _update_entity(ctx, _UpdateEntityInput(entity_id=target_a_id, label="甲方 V2"))
            # add_relation between the two pure-adds (resolves by label).
            await _add_relation(
                ctx,
                _AddRelationInput(
                    src="新增 1",
                    dst="新增 2",
                    label="串联",
                    interaction_type="information_flow",
                ),
            )

        asyncio.run(_run())
    finally:
        conn.close()


def _populate_fact_draft(db_path: Path, scene_id: str, session_id: str) -> str:
    conn = connect(db_path)
    try:
        ts = now()
        fact = EvidenceFact(
            id=new_id(),
            scene_id=scene_id,
            fact_type="metric_observation",
            subject_label="浙丽保",
            predicate="赔付率",
            object_text="三年累计赔付率 95.4%",
            metric_key="claim_ratio",
            value=95.4,
            value_text="95.4%",
            unit="%",
            time_period="三年累计",
            geography="丽水",
            source_doc_ids=["att_1"],
            linked_entity_ids=["ent_1"],
            material_type="interview",
            confidence="direct",
            created_via=CreatedVia.LLM_AGENT,
            citations=[
                Citation(
                    doc_id="att_1",
                    snippet="三年累计惠及221万人次，赔付6.2亿元，赔付率95.4%。",
                )
            ],
            draft_session_id=session_id,
            created_at=ts,
            updated_at=ts,
        )
        EvidenceFactsRepo(conn).insert(fact)
        return fact.id
    finally:
        conn.close()


def test_get_draft_counts_returns_zeros_for_empty_session(
    client: TestClient,
) -> None:
    scene_id = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    sess = client.post("/api/agent/sessions", json={"scene_id": scene_id}).json()
    r = client.get(f"/api/agent/sessions/{sess['id']}/drafts")
    assert r.status_code == 200
    body = r.json()
    assert body == {
        "entities": 0,
        "relations": 0,
        "groups": 0,
        "issues": 0,
        "solutions": 0,
        "facts": 0,
        "total": 0,
    }


def test_get_draft_counts_unknown_session_404(client: TestClient) -> None:
    r = client.get("/api/agent/sessions/ghost/drafts")
    assert r.status_code == 404
    assert r.json()["error_code"] == "AGENT_SESSION_NOT_FOUND"


def test_commit_endpoint_unknown_session_404(client: TestClient) -> None:
    r = client.post("/api/agent/sessions/ghost/commit")
    assert r.status_code == 404


def test_discard_endpoint_unknown_session_404(client: TestClient) -> None:
    r = client.post("/api/agent/sessions/ghost/discard")
    assert r.status_code == 404


def test_commit_promotes_drafts_to_committed(client: TestClient, db_path: Path) -> None:
    scene_id, session_id, a_id, _b_id = _seed_scene_with_two_entities(client)
    _populate_drafts_via_tools(db_path, scene_id, session_id, a_id)

    # Pre-commit: draft counts reflect what we just authored.
    counts = client.get(f"/api/agent/sessions/{session_id}/drafts").json()
    # 2 pure-add entities + 1 replacement draft for甲方 + 1 pure-add relation.
    assert counts["entities"] == 3
    assert counts["relations"] == 1
    assert counts["total"] == 4

    r = client.post(f"/api/agent/sessions/{session_id}/commit")
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["entities"] == {"added": 2, "replaced": 1, "deleted": 0}
    assert body["relations"] == {"added": 1, "replaced": 0, "deleted": 0}
    # Untouched tables come back as zeros.
    assert body["groups"] == {"added": 0, "replaced": 0, "deleted": 0}
    assert body["total"] == 4

    # Post-commit: zero drafts, original entity now has updated label.
    after = client.get(f"/api/agent/sessions/{session_id}/drafts").json()
    assert after["total"] == 0
    a_now = client.get(f"/api/entities/{a_id}").json()
    assert a_now["label"] == "甲方 V2"


def test_commit_promotes_fact_drafts_and_includes_counts(
    client: TestClient, db_path: Path
) -> None:
    scene_id = client.post("/api/scenes", json={"name": "Fact Scene"}).json()["id"]
    session_id = client.post("/api/agent/sessions", json={"scene_id": scene_id}).json()["id"]
    fact_id = _populate_fact_draft(db_path, scene_id, session_id)

    counts = client.get(f"/api/agent/sessions/{session_id}/drafts").json()
    assert counts["facts"] == 1
    assert counts["total"] == 1

    r = client.post(f"/api/agent/sessions/{session_id}/commit")
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["facts"] == {"added": 1, "replaced": 0, "deleted": 0}
    assert body["total"] == 1

    after = client.get(f"/api/agent/sessions/{session_id}/drafts").json()
    assert after["facts"] == 0
    facts = client.get(f"/api/scenes/{scene_id}/facts").json()["items"]
    assert [item["id"] for item in facts] == [fact_id]


def test_discard_drops_drafts_and_leaves_originals_intact(
    client: TestClient, db_path: Path
) -> None:
    scene_id, session_id, a_id, _b_id = _seed_scene_with_two_entities(client)
    _populate_drafts_via_tools(db_path, scene_id, session_id, a_id)

    r = client.post(f"/api/agent/sessions/{session_id}/discard")
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["entities"] == 3
    assert body["relations"] == 1
    assert body["total"] == 4

    after = client.get(f"/api/agent/sessions/{session_id}/drafts").json()
    assert after["total"] == 0
    # Original 甲方 still has its original label — discard never touches originals.
    a_now = client.get(f"/api/entities/{a_id}").json()
    assert a_now["label"] == "甲方"


def test_get_draft_items_returns_empty_for_clean_session(
    client: TestClient,
) -> None:
    scene_id = client.post("/api/scenes", json={"name": "S"}).json()["id"]
    sess = client.post("/api/agent/sessions", json={"scene_id": scene_id}).json()
    r = client.get(f"/api/agent/sessions/{sess['id']}/drafts/items")
    assert r.status_code == 200
    assert r.json() == {"events": []}


def test_get_draft_items_unknown_session_404(client: TestClient) -> None:
    r = client.get("/api/agent/sessions/ghost/drafts/items")
    assert r.status_code == 404
    assert r.json()["error_code"] == "AGENT_SESSION_NOT_FOUND"


def test_get_draft_items_replays_added_updated_and_deleted(
    client: TestClient, db_path: Path
) -> None:
    """The hydration endpoint must yield the same draft_* event shapes
    the runner emits during a live turn — added, updated (replacement
    of a committed row), and deleted (tombstone keyed on ORIGINAL id)."""
    scene_id, session_id, a_id, b_id = _seed_scene_with_two_entities(client)
    # Populate: 2 pure-adds + 1 replacement (on甲方) + 1 relation pure-add.
    _populate_drafts_via_tools(db_path, scene_id, session_id, a_id)
    # Plus a tombstone on乙方 so we exercise the deleted-event branch.
    conn = connect(db_path)
    ctx = ToolContext(conn=conn, scene_id=scene_id, session_id=session_id)
    try:
        asyncio.run(_delete_entity(ctx, _DeleteEntityInput(entity_id=b_id)))
    finally:
        conn.close()

    r = client.get(f"/api/agent/sessions/{session_id}/drafts/items")
    assert r.status_code == 200
    events = r.json()["events"]

    by_type: dict[str, list[dict]] = {}
    for e in events:
        by_type.setdefault(e["type"], []).append(e)

    # 2 pure-add entities + 1 replacement on甲方 + 1 tombstone on乙方.
    assert len(by_type.get("draft_entity_added", [])) == 2
    assert len(by_type.get("draft_entity_updated", [])) == 1
    assert len(by_type.get("draft_entity_deleted", [])) == 1
    # Replacement carries the OLD entity's id in draft_replaces_id, and
    # its draft_session_id stamps the session that owns it.
    upd = by_type["draft_entity_updated"][0]
    assert upd["draft_replaces_id"] == a_id
    assert upd["label"] == "甲方 V2"
    assert upd["draft_session_id"] == session_id
    # Tombstone replays with the ORIGINAL id, not the draft's own id —
    # otherwise the canvas would tombstone the wrong row on hydration.
    assert by_type["draft_entity_deleted"][0]["id"] == b_id

    # 1 relation between the two pure-adds; it should appear as added.
    rels = by_type.get("draft_relation_added", [])
    assert len(rels) == 1
    rel = rels[0]
    assert rel["label"] == "串联"
    # Relation src/dst are the draft entities' own ids; label_lookup
    # resolves them to "新增 1" / "新增 2".
    assert rel["src_label"] == "新增 1"
    assert rel["dst_label"] == "新增 2"


def test_get_draft_items_orders_entities_before_relations(
    client: TestClient, db_path: Path
) -> None:
    """Relations need entity drafts in the lookup, so entities must
    arrive first; otherwise the frontend reducer might receive a
    relation that points at an unknown id."""
    scene_id, session_id, a_id, _b_id = _seed_scene_with_two_entities(client)
    _populate_drafts_via_tools(db_path, scene_id, session_id, a_id)
    events = client.get(f"/api/agent/sessions/{session_id}/drafts/items").json()["events"]
    first_relation = next(
        (i for i, e in enumerate(events) if e["type"].startswith("draft_relation_")),
        None,
    )
    last_entity = max(
        (i for i, e in enumerate(events) if e["type"].startswith("draft_entity_")),
        default=-1,
    )
    assert first_relation is not None
    assert last_entity < first_relation


def test_commit_then_delete_cascades_to_relations(client: TestClient, db_path: Path) -> None:
    """Tombstones on entity drafts cascade to relation drafts; the commit
    path must apply the tombstones in order so the soft-deletes hold."""
    scene_id, session_id, a_id, b_id = _seed_scene_with_two_entities(client)
    # First commit a relation between A and B so we have a committed edge to delete.
    rel = client.post(
        "/api/relations",
        json={
            "src_id": a_id,
            "dst_id": b_id,
            "scene_ids": [scene_id],
            "label": "存在",
            "interaction_type": "other",
        },
    ).json()
    rel_id = rel["id"]
    # Now via tool: delete entity A. Cascade should tombstone the relation too.
    conn = connect(db_path)
    ctx = ToolContext(conn=conn, scene_id=scene_id, session_id=session_id)
    try:
        asyncio.run(_delete_entity(ctx, _DeleteEntityInput(entity_id=a_id)))
    finally:
        conn.close()
    r = client.post(f"/api/agent/sessions/{session_id}/commit").json()
    assert r["entities"] == {"added": 0, "replaced": 0, "deleted": 1}
    assert r["relations"]["deleted"] == 1
    # Entity is now soft-deleted (404 from public GET).
    assert client.get(f"/api/entities/{a_id}").status_code == 404
    # Relation is no longer in the scene's listing (soft-deleted).
    rels = client.get(f"/api/relations?scene_id={scene_id}").json()
    assert all(r["id"] != rel_id for r in rels["items"])
