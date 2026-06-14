"""source_refs is derived from citations, not stored independently."""

from __future__ import annotations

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
    from pathlib import Path

    import duckdb


def _entity(label: str, citations: list[Citation]) -> Entity:
    ts = now()
    return Entity(
        id=new_id(),
        label=label,
        actor_type="payer",
        citations=citations,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def _relation(label: str, citations: list[Citation]) -> Relation:
    ts = now()
    return Relation(
        id=new_id(),
        src_id="entity-a",
        dst_id="entity-b",
        label=label,
        interaction_type=EdgeType.OTHER,
        direction=Direction.DIRECTED,
        citations=citations,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def _issue(label: str, citations: list[Citation]) -> Issue:
    ts = now()
    return Issue(
        id=new_id(),
        scene_id="scene-a",
        label=label,
        severity=Severity.MEDIUM,
        status=IssueStatus.OPEN,
        citations=citations,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def _solution(label: str, citations: list[Citation]) -> Solution:
    ts = now()
    return Solution(
        id=new_id(),
        issue_id="issue-a",
        label=label,
        citations=citations,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def _persist_scene(conn: duckdb.DuckDBPyConnection, scene_id: str = "scene-a") -> None:
    ts = now()
    ScenesRepo(conn).insert(
        Scene(
            id=scene_id,
            name=f"{scene_id}-name",
            created_at=ts,
            updated_at=ts,
        )
    )


def _persist_issue(conn: duckdb.DuckDBPyConnection, issue_id: str = "issue-a") -> None:
    _persist_scene(conn)
    ts = now()
    IssuesRepo(conn).insert(
        Issue(
            id=issue_id,
            scene_id="scene-a",
            label=f"{issue_id}-label",
            severity=Severity.MEDIUM,
            status=IssueStatus.OPEN,
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )


def test_entity_source_refs_are_sorted_unique_doc_ids_from_citations() -> None:
    entity = _entity(
        "派生来源实体",
        [
            Citation(doc_id="doc-b", snippet="乙"),
            Citation(doc_id="doc-a", snippet="甲"),
            Citation(doc_id="doc-b", snippet="乙重复"),
        ],
    )

    assert entity.source_refs == ["doc-a", "doc-b"]


def test_relation_source_refs_are_sorted_unique_doc_ids_from_citations() -> None:
    relation = _relation(
        "派生来源关系",
        [
            Citation(doc_id="doc-b", snippet="乙"),
            Citation(doc_id="doc-a", snippet="甲"),
            Citation(doc_id="doc-b", snippet="乙重复"),
        ],
    )

    assert relation.source_refs == ["doc-a", "doc-b"]


def test_issue_source_refs_are_sorted_unique_doc_ids_from_citations() -> None:
    issue = _issue(
        "派生来源问题",
        [
            Citation(doc_id="doc-b", snippet="乙"),
            Citation(doc_id="doc-a", snippet="甲"),
            Citation(doc_id="doc-b", snippet="乙重复"),
        ],
    )

    assert issue.source_refs == ["doc-a", "doc-b"]


def test_solution_source_refs_are_sorted_unique_doc_ids_from_citations() -> None:
    solution = _solution(
        "派生来源方案",
        [
            Citation(doc_id="doc-b", snippet="乙"),
            Citation(doc_id="doc-a", snippet="甲"),
            Citation(doc_id="doc-b", snippet="乙重复"),
        ],
    )

    assert solution.source_refs == ["doc-a", "doc-b"]


def test_entity_source_refs_round_trip_from_citations(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    entity = _entity(
        "派生入库实体",
        [
            Citation(doc_id="doc-z", snippet="后"),
            Citation(doc_id="doc-a", snippet="前"),
        ],
    )
    repo.insert(entity)

    fetched = repo.get(entity.id)
    assert fetched.source_refs == ["doc-a", "doc-z"]


def test_relation_source_refs_round_trip_from_citations(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = RelationsRepo(migrated_conn)
    relation = _relation(
        "派生入库关系",
        [
            Citation(doc_id="doc-z", snippet="后"),
            Citation(doc_id="doc-a", snippet="前"),
        ],
    )
    repo.insert(relation)

    fetched = repo.get(relation.id)
    assert fetched.source_refs == ["doc-a", "doc-z"]


def test_issue_source_refs_round_trip_from_citations(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    _persist_scene(migrated_conn)
    repo = IssuesRepo(migrated_conn)
    issue = _issue(
        "派生入库问题",
        [
            Citation(doc_id="doc-z", snippet="后"),
            Citation(doc_id="doc-a", snippet="前"),
        ],
    )
    repo.insert(issue)

    fetched = repo.get(issue.id)
    assert fetched.source_refs == ["doc-a", "doc-z"]


def test_solution_source_refs_round_trip_from_citations(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    _persist_issue(migrated_conn)
    repo = SolutionsRepo(migrated_conn)
    solution = _solution(
        "派生入库方案",
        [
            Citation(doc_id="doc-z", snippet="后"),
            Citation(doc_id="doc-a", snippet="前"),
        ],
    )
    repo.insert(solution)

    fetched = repo.get(solution.id)
    assert fetched.source_refs == ["doc-a", "doc-z"]


def test_entity_table_no_longer_has_source_refs_column(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    columns = {
        str(row[1]) for row in migrated_conn.execute("PRAGMA table_info('entities')").fetchall()
    }
    assert "source_refs" not in columns


def test_solution_table_no_longer_has_source_refs_column(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    columns = {
        str(row[1]) for row in migrated_conn.execute("PRAGMA table_info('solutions')").fetchall()
    }
    assert "source_refs" not in columns


def test_copy_fields_keep_citations_but_not_source_refs() -> None:
    from bot050.persistence.repositories import entities, issues, relations, solutions

    for copy_fields in (
        entities._COPY_FIELDS,
        relations._COPY_FIELDS,
        issues._COPY_FIELDS,
        solutions._COPY_FIELDS,
    ):
        assert "citations" in copy_fields
        assert "source_refs" not in copy_fields


def test_relation_table_no_longer_has_source_refs_column(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    columns = {
        str(row[1]) for row in migrated_conn.execute("PRAGMA table_info('relations')").fetchall()
    }
    assert "source_refs" not in columns


def test_issue_table_no_longer_has_source_refs_column(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    columns = {
        str(row[1]) for row in migrated_conn.execute("PRAGMA table_info('issues')").fetchall()
    }
    assert "source_refs" not in columns


def test_legacy_version_32_database_still_drops_source_refs(
    db_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Some local DBs recorded an older version-32 migration before current
    0032_drop_source_refs existed. They still need a forward repair migration
    because the runner keys off version number, not description."""
    import bot050.persistence.migrations as migrations_module
    from bot050.persistence.db import connect
    from bot050.persistence.migrations import discover_migrations, migrate

    all_migrations = discover_migrations()
    monkeypatch.setattr(
        migrations_module,
        "discover_migrations",
        lambda: [(v, p) for v, p in all_migrations if v < 32],
    )
    migrate(db_path)

    conn = connect(db_path)
    try:
        conn.execute(
            "INSERT INTO schema_versions(version, description) "
            "VALUES (32, '0032_issues_solutions_dedup')"
        )
    finally:
        conn.close()

    monkeypatch.setattr(migrations_module, "discover_migrations", lambda: all_migrations)
    migrate(db_path)

    conn = connect(db_path)
    try:
        for table in ("entities", "relations", "issues", "solutions"):
            columns = {
                str(row[1]) for row in conn.execute(f"PRAGMA table_info('{table}')").fetchall()
            }
            assert "source_refs" not in columns
        assert conn.execute("SELECT 1 FROM schema_versions WHERE version = 35").fetchone() == (1,)
    finally:
        conn.close()
