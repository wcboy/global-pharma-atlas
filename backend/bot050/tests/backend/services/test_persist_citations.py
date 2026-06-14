"""Tests for the shared citation persistence helper."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

import pytest

from bot050.persistence.ids import new_id
from bot050.persistence.models import Citation, Entity, Issue, Relation, Scene, Solution
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.repositories.solutions import SolutionsRepo
from bot050.persistence.types import CreatedVia, Direction, EdgeType, IssueStatus, Severity

if TYPE_CHECKING:
    import duckdb


def _helper():
    try:
        from bot050.services.citations import persist_citations
    except ModuleNotFoundError:
        pytest.fail("persist_citations helper is missing")
    return persist_citations


def _entity(label: str, *, citations: list[Citation] | None = None) -> Entity:
    ts = now()
    return Entity(
        id=new_id(),
        label=label,
        actor_type="payer",
        citations=list(citations or []),
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def _relation(label: str, *, citations: list[Citation] | None = None) -> Relation:
    ts = now()
    return Relation(
        id=new_id(),
        src_id="entity-a",
        dst_id="entity-b",
        label=label,
        interaction_type=EdgeType.OTHER,
        direction=Direction.DIRECTED,
        citations=list(citations or []),
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def _issue(
    label: str, *, issue_id: str = "issue-a", citations: list[Citation] | None = None
) -> Issue:
    ts = now()
    return Issue(
        id=issue_id,
        scene_id="scene-a",
        label=label,
        severity=Severity.MEDIUM,
        status=IssueStatus.OPEN,
        citations=list(citations or []),
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def _solution(
    label: str,
    *,
    issue_id: str = "issue-a",
    citations: list[Citation] | None = None,
) -> Solution:
    ts = now()
    return Solution(
        id=new_id(),
        issue_id=issue_id,
        label=label,
        citations=list(citations or []),
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def _persist_scene(conn: duckdb.DuckDBPyConnection) -> None:
    ts = now()
    ScenesRepo(conn).insert(
        Scene(
            id="scene-a",
            name="引用场景",
            created_at=ts,
            updated_at=ts,
        )
    )


def test_persist_citations_updates_citations_without_writing_source_refs(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    persist_citations = _helper()
    repo = EntitiesRepo(conn)
    entity = _entity("引用实体")
    repo.insert(entity)

    citations = [
        Citation(doc_id="doc-b", snippet="乙片段", offset_start=8, offset_end=12),
        Citation(doc_id="doc-a", snippet="甲片段"),
    ]
    persist_citations(repo, entity.id, citations)

    fetched = repo.get(entity.id)
    assert [c.model_dump() for c in fetched.citations] == [c.model_dump() for c in citations]
    assert fetched.source_refs == ["doc-a", "doc-b"]


@pytest.mark.parametrize(
    "citation",
    [
        Citation(doc_id="", snippet="empty doc id"),
        Citation(doc_id="   ", snippet="blank doc id"),
        Citation(doc_id="doc-a", snippet="bad offsets", offset_start=9, offset_end=3),
    ],
)
def test_persist_citations_rejects_invalid_citations(
    conn: duckdb.DuckDBPyConnection, citation: Citation
) -> None:
    persist_citations = _helper()
    repo = EntitiesRepo(conn)
    entity = _entity("校验实体")
    repo.insert(entity)

    with pytest.raises(ValueError):
        persist_citations(repo, entity.id, [citation])


def test_repo_inserts_route_citation_writes_through_helper(
    conn: duckdb.DuckDBPyConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_persist = _helper()
    citations = [Citation(doc_id="doc-a", snippet="甲片段")]
    calls: list[tuple[str, str, list[Citation]]] = []

    def spy(repo: object, row_id: str, values: list[Citation], **kwargs: object) -> None:
        assert kwargs == {}
        calls.append((type(repo).__name__, row_id, list(values)))
        real_persist(repo, row_id, values)

    cases = [
        (
            "bot050.persistence.repositories.entities",
            EntitiesRepo(conn),
            _entity("路由实体", citations=citations),
        ),
        (
            "bot050.persistence.repositories.relations",
            RelationsRepo(conn),
            _relation("路由关系", citations=citations),
        ),
    ]

    _persist_scene(conn)
    issue = _issue("路由问题", citations=citations)
    cases.append(("bot050.persistence.repositories.issues", IssuesRepo(conn), issue))
    IssuesRepo(conn).insert(_issue("父问题", issue_id="solution-parent"))
    cases.append(
        (
            "bot050.persistence.repositories.solutions",
            SolutionsRepo(conn),
            _solution("路由方案", issue_id="solution-parent", citations=citations),
        )
    )

    for module_path, repo, row in cases:
        module = importlib.import_module(module_path)
        assert hasattr(module, "persist_citations")
        monkeypatch.setattr(module, "persist_citations", spy)

        repo.insert(row)
        fetched = repo.get(row.id)
        assert [c.model_dump() for c in fetched.citations] == [c.model_dump() for c in citations]

    assert [(repo_name, row_id) for repo_name, row_id, _ in calls] == [
        ("EntitiesRepo", cases[0][2].id),
        ("RelationsRepo", cases[1][2].id),
        ("IssuesRepo", issue.id),
        ("SolutionsRepo", cases[3][2].id),
    ]
