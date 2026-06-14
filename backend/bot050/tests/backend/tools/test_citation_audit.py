"""Tests for the citation audit CLI."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from bot050.persistence.db import connect
from bot050.persistence.ids import new_id
from bot050.persistence.migrations import migrate
from bot050.persistence.models import Citation, Entity, Issue, Scene, Solution
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.repositories.solutions import SolutionsRepo
from bot050.persistence.types import CreatedVia, IssueStatus, Severity

if TYPE_CHECKING:
    import duckdb


def _main():
    try:
        from bot050.tools.citation_audit import main
    except ModuleNotFoundError:
        pytest.fail("citation_audit CLI is missing")
    return main


def _seed_scene(conn: duckdb.DuckDBPyConnection) -> str:
    ts = now()
    scene = Scene(id=new_id(), name="审计场景", created_at=ts, updated_at=ts)
    ScenesRepo(conn).insert(scene)
    return scene.id


def _seed_entity(
    conn: duckdb.DuckDBPyConnection,
    label: str,
    *,
    created_via: CreatedVia,
    citations: list[Citation] | None = None,
) -> Entity:
    ts = now()
    entity = Entity(
        id=new_id(),
        label=label,
        actor_type="payer",
        citations=list(citations or []),
        created_via=created_via,
        created_at=ts,
        updated_at=ts,
    )
    EntitiesRepo(conn).insert(entity)
    return entity


def _seed_issue(
    conn: duckdb.DuckDBPyConnection,
    scene_id: str,
    label: str,
    *,
    citations: list[Citation] | None = None,
) -> Issue:
    ts = now()
    issue = Issue(
        id=new_id(),
        scene_id=scene_id,
        label=label,
        severity=Severity.HIGH,
        status=IssueStatus.OPEN,
        citations=list(citations or []),
        created_via=CreatedVia.LLM_DOC,
        created_at=ts,
        updated_at=ts,
    )
    IssuesRepo(conn).insert(issue)
    return issue


def _seed_solution(
    conn: duckdb.DuckDBPyConnection,
    issue_id: str,
    *,
    citations: list[Citation] | None = None,
) -> None:
    ts = now()
    SolutionsRepo(conn).insert(
        Solution(
            id=new_id(),
            issue_id=issue_id,
            label="补齐引用治理",
            citations=list(citations or []),
            created_via=CreatedVia.MANUAL,
            created_at=ts,
            updated_at=ts,
        )
    )


def test_citation_audit_writes_report_with_coverage_and_anomalies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main = _main()
    db_path = tmp_path / "audit.duckdb"
    migrate(db_path)
    conn = connect(db_path)
    try:
        scene_id = _seed_scene(conn)
        _seed_entity(
            conn,
            "有引用实体",
            created_via=CreatedVia.LLM_DOC,
            citations=[Citation(doc_id="doc-a", snippet="实体证据")],
        )
        _seed_entity(conn, "缺引用实体", created_via=CreatedVia.LLM_DOC)
        issue = _seed_issue(conn, scene_id, "缺引用问题")
        _seed_solution(
            conn,
            issue.id,
            citations=[Citation(doc_id="doc-b", snippet="方案证据")],
        )
    finally:
        conn.close()

    monkeypatch.chdir(tmp_path)
    exit_code = main(["--db-path", str(db_path), "--all-scenes"])

    assert exit_code == 0
    report = (tmp_path / "audit_report.md").read_text(encoding="utf-8")
    assert "| Table | Total Rows | Rows With Citations | Coverage % | Median Citations |" in report
    assert "| entities | 2 | 1 | 50.0% | 0.5 |" in report
    assert "| solutions | 1 | 1 | 100.0% | 1.0 |" in report
    assert "缺引用实体" in report
    assert "缺引用问题" in report
    assert "llm_doc" in report
    assert "ANOMALY" in report
