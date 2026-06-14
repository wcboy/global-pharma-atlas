"""SolutionsRepo basic CRUD: insert, get, list_by_issue, update, soft-delete.

Draft-layer behaviour is exercised by `test_drafts.py`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.persistence.ids import new_id
from bot050.persistence.models import Issue, Solution
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.scenes import ScenesRepo
from bot050.persistence.repositories.solutions import SolutionsRepo
from bot050.persistence.types import CreatedVia, IssueStatus, Severity

if TYPE_CHECKING:
    import duckdb


def _seed_issue(conn: duckdb.DuckDBPyConnection, scene_id: str) -> Issue:
    """Insert a scene + issue and return the issue (its id is the FK target)."""
    issues = IssuesRepo(conn)
    ts = now()
    issue = Issue(
        id=new_id(),
        scene_id=scene_id,
        label="数据不通",
        severity=Severity.HIGH,
        status=IssueStatus.OPEN,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )
    issues.insert(issue)
    return issue


def _seed_scene(conn: duckdb.DuckDBPyConnection) -> str:
    """Create a scene and return its id."""
    from bot050.persistence.models import Scene

    scenes = ScenesRepo(conn)
    ts = now()
    s = Scene(id=new_id(), name="测试场景", created_at=ts, updated_at=ts)
    scenes.insert(s)
    return s.id


def _make_solution(issue_id: str, label: str, **kwargs) -> Solution:
    ts = now()
    return Solution(
        id=new_id(),
        issue_id=issue_id,
        label=label,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
        **kwargs,
    )


def test_insert_and_get(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    scene_id = _seed_scene(migrated_conn)
    issue = _seed_issue(migrated_conn, scene_id)
    repo = SolutionsRepo(migrated_conn)
    sol = _make_solution(issue.id, "搭建数据中台", description="集中接入七项业务")
    repo.insert(sol)
    fetched = repo.get(sol.id)
    assert fetched.label == "搭建数据中台"
    assert fetched.description == "集中接入七项业务"
    assert fetched.status == "proposed"  # default


def test_list_by_issue_orders_by_created_at(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    scene_id = _seed_scene(migrated_conn)
    issue = _seed_issue(migrated_conn, scene_id)
    repo = SolutionsRepo(migrated_conn)
    a = _make_solution(issue.id, "方案 A")
    b = _make_solution(issue.id, "方案 B")
    repo.insert(a)
    repo.insert(b)
    found = repo.list_by_issue(issue.id)
    assert [s.label for s in found] == ["方案 A", "方案 B"]


def test_update_label_and_status(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    scene_id = _seed_scene(migrated_conn)
    issue = _seed_issue(migrated_conn, scene_id)
    repo = SolutionsRepo(migrated_conn)
    sol = _make_solution(issue.id, "draft 名")
    repo.insert(sol)
    repo.update(sol.id, label="正式名", status="adopted")
    fetched = repo.get(sol.id)
    assert fetched.label == "正式名"
    assert fetched.status == "adopted"


def test_soft_delete_hides_from_list(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    scene_id = _seed_scene(migrated_conn)
    issue = _seed_issue(migrated_conn, scene_id)
    repo = SolutionsRepo(migrated_conn)
    sol = _make_solution(issue.id, "删除我")
    repo.insert(sol)
    repo.soft_delete(sol.id)
    assert repo.list_by_issue(issue.id) == []
    # get() still returns the row (soft-deleted, not hard-deleted)
    assert repo.get(sol.id).deleted_at is not None


def test_soft_delete_by_issue_cascades(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    scene_id = _seed_scene(migrated_conn)
    issue = _seed_issue(migrated_conn, scene_id)
    repo = SolutionsRepo(migrated_conn)
    repo.insert(_make_solution(issue.id, "A"))
    repo.insert(_make_solution(issue.id, "B"))
    assert len(repo.list_by_issue(issue.id)) == 2
    repo.soft_delete_by_issue(issue.id)
    assert repo.list_by_issue(issue.id) == []
