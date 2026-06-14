"""merge_entities — destructive folding of secondary into primary.

Mirrors the read-only contract of `find_merge_candidates` (same module)
but actually mutates. The 5 invariants (one test per group below):

1. primary.aliases ∪= {secondary.label} ∪ secondary.aliases  (dedup)
2. primary.citations += secondary.citations                   (dedup by tuple key)
3. relations.src_id == secondary  → primary
4. relations.dst_id == secondary  → primary
5. issues.anchored_entity_ids: secondary → primary            (dedup, preserve order)
6. secondary soft-deleted                                     (deleted_at set)

Plus: dry_run returns the same MergeResult but writes nothing; guard
rejects self-merge and cross-actor_type pairs; all writes share one
commit_id so the timeline groups the fan-out as one logical edit.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from bot050.persistence.ids import new_id
from bot050.persistence.models import Citation, Entity, Issue, Relation
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.revisions import RevisionsRepo
from bot050.persistence.types import (
    CreatedVia,
    Direction,
    EdgeType,
    IssueStatus,
    NodeKind,
    Severity,
)
from bot050.services.entity_merge import merge_entities

if TYPE_CHECKING:
    import duckdb


def _ent(
    label: str,
    *,
    actor_type: str = "provider",
    aliases: list[str] | None = None,
    citations: list[Citation] | None = None,
) -> Entity:
    ts = datetime.now(tz=UTC)
    return Entity(
        id=new_id(),
        label=label,
        node_kind=NodeKind.ACTOR,
        actor_type=actor_type,
        aliases=aliases or [],
        citations=citations or [],
        created_via=CreatedVia.MANUAL,
        attributes={},
        extra={},
        tags=[],
        sub_entity_ids=[],
        secondary_actor_types=[],
        created_at=ts,
        updated_at=ts,
    )


def _cit(doc_id: str, snippet: str = "snip") -> Citation:
    return Citation(doc_id=doc_id, snippet=snippet)


def _rel(src_id: str, dst_id: str, *, scene_ids: tuple[str, ...] = ("s1",)) -> Relation:
    ts = datetime.now(tz=UTC)
    return Relation(
        id=new_id(),
        src_id=src_id,
        dst_id=dst_id,
        scene_ids=list(scene_ids),
        label="rel",
        interaction_type=EdgeType.SERVICE_FLOW,
        direction=Direction.DIRECTED,
        created_via=CreatedVia.MANUAL,
        citations=[],
        attributes={},
        extra={},
        tags=[],
        created_at=ts,
        updated_at=ts,
    )


def _iss(scene_id: str, *, anchored: tuple[str, ...] = ()) -> Issue:
    ts = datetime.now(tz=UTC)
    return Issue(
        id=new_id(),
        scene_id=scene_id,
        label="药价虚高",
        severity=Severity.HIGH,
        status=IssueStatus.OPEN,
        anchored_entity_ids=list(anchored),
        anchored_relation_ids=[],
        source_doc_ids=[],
        created_via=CreatedVia.MANUAL,
        citations=[],
        attributes={},
        extra={},
        tags=[],
        created_at=ts,
        updated_at=ts,
    )


def _setup_two(conn: duckdb.DuckDBPyConnection, **kw) -> tuple[Entity, Entity, EntitiesRepo]:
    repo = EntitiesRepo(conn)
    primary_kw = kw.pop("primary", {})
    secondary_kw = kw.pop("secondary", {})
    primary = _ent("国家卫生健康委员会", **primary_kw)
    secondary = _ent("国家卫健委员会", **secondary_kw)
    repo.insert(primary)
    repo.insert(secondary)
    return primary, secondary, repo


def test_merge_unions_aliases_with_secondary_label(conn: duckdb.DuckDBPyConnection) -> None:
    primary, secondary, repo = _setup_two(conn)

    result = merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=RelationsRepo(conn),
        issues_repo=IssuesRepo(conn),
        actor="test:merge",
        commit_id="commit-1",
    )

    refreshed = repo.get(primary.id)
    assert secondary.label in refreshed.aliases
    assert result.added_aliases == [secondary.label]


def test_merge_dedupes_existing_aliases(conn: duckdb.DuckDBPyConnection) -> None:
    """If primary already has the secondary's label as an alias, don't double-add."""
    primary, secondary, repo = _setup_two(
        conn,
        primary={"aliases": ["国家卫健委员会", "卫健委"]},
        secondary={"aliases": ["卫健委"]},
    )

    merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=RelationsRepo(conn),
        issues_repo=IssuesRepo(conn),
        actor="test:merge",
        commit_id="commit-1",
    )

    refreshed = repo.get(primary.id)
    assert refreshed.aliases.count("国家卫健委员会") == 1
    assert refreshed.aliases.count("卫健委") == 1


def test_merge_unions_citations(conn: duckdb.DuckDBPyConnection) -> None:
    primary, secondary, repo = _setup_two(
        conn,
        primary={"citations": [_cit("doc-A")]},
        secondary={"citations": [_cit("doc-B"), _cit("doc-C")]},
    )

    result = merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=RelationsRepo(conn),
        issues_repo=IssuesRepo(conn),
        actor="test:merge",
        commit_id="commit-1",
    )

    refreshed = repo.get(primary.id)
    doc_ids = sorted(c.doc_id for c in refreshed.citations)
    assert doc_ids == ["doc-A", "doc-B", "doc-C"]
    assert result.merged_citation_count == 2


def test_merge_dedupes_citations_by_doc_and_offsets(conn: duckdb.DuckDBPyConnection) -> None:
    primary, secondary, repo = _setup_two(
        conn,
        primary={"citations": [Citation(doc_id="doc-A", snippet="x", offset_start=0, offset_end=3)]},
        secondary={
            "citations": [Citation(doc_id="doc-A", snippet="x", offset_start=0, offset_end=3)]
        },
    )

    result = merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=RelationsRepo(conn),
        issues_repo=IssuesRepo(conn),
        actor="test:merge",
        commit_id="commit-1",
    )

    refreshed = repo.get(primary.id)
    assert len(refreshed.citations) == 1
    assert result.merged_citation_count == 0


def test_merge_redirects_relation_src(conn: duckdb.DuckDBPyConnection) -> None:
    primary, secondary, repo = _setup_two(conn)
    third = _ent("某医院", actor_type="provider")
    repo.insert(third)
    rels = RelationsRepo(conn)
    rel = _rel(secondary.id, third.id)
    rels.insert(rel)

    result = merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=rels,
        issues_repo=IssuesRepo(conn),
        actor="test:merge",
        commit_id="commit-1",
    )

    refreshed = rels.get(rel.id)
    assert refreshed.src_id == primary.id
    assert refreshed.dst_id == third.id
    assert result.relations_redirected == 1


def test_merge_redirects_relation_dst(conn: duckdb.DuckDBPyConnection) -> None:
    primary, secondary, repo = _setup_two(conn)
    third = _ent("某药企", actor_type="provider")
    repo.insert(third)
    rels = RelationsRepo(conn)
    rel = _rel(third.id, secondary.id)
    rels.insert(rel)

    merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=rels,
        issues_repo=IssuesRepo(conn),
        actor="test:merge",
        commit_id="commit-1",
    )

    refreshed = rels.get(rel.id)
    assert refreshed.src_id == third.id
    assert refreshed.dst_id == primary.id


def test_merge_swaps_issue_anchor(conn: duckdb.DuckDBPyConnection) -> None:
    """An issue anchored to secondary must be re-anchored to primary
    after merge — the issue's evidence trail still applies, just under
    the surviving identity."""

    primary, secondary, repo = _setup_two(conn)
    issues = IssuesRepo(conn)

    # Need a real scene row for the FK to hold.

    scene_id = new_id()
    ts = datetime.now(tz=UTC)
    conn.execute(
        "INSERT INTO scenes(id, name, description, schema_version, attributes, tags, extra, "
        "deleted_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?::JSON, ?, ?::JSON, ?, ?, ?)",
        [
            scene_id,
            "测试场景",
            None,
            1,
            "{}",
            [],
            "{}",
            None,
            ts,
            ts,
        ],
    )

    issue = _iss(scene_id, anchored=(secondary.id, "other-eid"))
    issues.insert(issue)

    result = merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=RelationsRepo(conn),
        issues_repo=issues,
        actor="test:merge",
        commit_id="commit-1",
    )

    refreshed = issues.get(issue.id)
    assert primary.id in refreshed.anchored_entity_ids
    assert secondary.id not in refreshed.anchored_entity_ids
    assert "other-eid" in refreshed.anchored_entity_ids
    assert result.issues_swapped == 1


def test_merge_swaps_issue_anchor_dedupes(conn: duckdb.DuckDBPyConnection) -> None:
    """If both primary and secondary are anchored to the same issue, the
    post-merge anchor list must contain primary exactly once."""

    primary, secondary, repo = _setup_two(conn)
    issues = IssuesRepo(conn)

    scene_id = new_id()
    ts = datetime.now(tz=UTC)
    conn.execute(
        "INSERT INTO scenes(id, name, description, schema_version, attributes, tags, extra, "
        "deleted_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?::JSON, ?, ?::JSON, ?, ?, ?)",
        [scene_id, "s", None, 1, "{}", [], "{}", None, ts, ts],
    )

    issue = _iss(scene_id, anchored=(primary.id, secondary.id))
    issues.insert(issue)

    merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=RelationsRepo(conn),
        issues_repo=issues,
        actor="test:merge",
        commit_id="commit-1",
    )

    refreshed = issues.get(issue.id)
    assert refreshed.anchored_entity_ids.count(primary.id) == 1
    assert secondary.id not in refreshed.anchored_entity_ids


def test_merge_soft_deletes_secondary(conn: duckdb.DuckDBPyConnection) -> None:
    primary, secondary, repo = _setup_two(conn)

    merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=RelationsRepo(conn),
        issues_repo=IssuesRepo(conn),
        actor="test:merge",
        commit_id="commit-1",
    )

    assert repo.get(secondary.id).deleted_at is not None
    assert repo.get(primary.id).deleted_at is None


def test_merge_dry_run_writes_nothing(conn: duckdb.DuckDBPyConnection) -> None:
    """dry_run must compute deltas (so UI can preview them) but leave the
    DB untouched — primary unchanged, secondary alive, relations
    unchanged, audit log empty for this commit_id."""

    primary, secondary, repo = _setup_two(
        conn,
        primary={"citations": [_cit("doc-A")]},
        secondary={"citations": [_cit("doc-B")]},
    )
    rels = RelationsRepo(conn)
    third = _ent("第三方")
    repo.insert(third)
    rel = _rel(secondary.id, third.id)
    rels.insert(rel)

    primary_before = repo.get(primary.id)

    result = merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=rels,
        issues_repo=IssuesRepo(conn),
        actor="test:merge",
        commit_id="commit-dry",
        dry_run=True,
    )

    assert result.dry_run is True
    # Deltas still surfaced
    assert result.added_aliases == [secondary.label]
    assert result.merged_citation_count == 1
    assert result.relations_redirected == 1
    # DB untouched
    assert repo.get(primary.id).aliases == primary_before.aliases
    assert len(repo.get(primary.id).citations) == 1
    assert repo.get(secondary.id).deleted_at is None
    assert rels.get(rel.id).src_id == secondary.id
    # No audit revisions for this commit
    assert RevisionsRepo(conn).list_by_commit("commit-dry") == []


def test_merge_self_id_raises(conn: duckdb.DuckDBPyConnection) -> None:
    primary, _secondary, repo = _setup_two(conn)
    with pytest.raises(ValueError, match="self"):
        merge_entities(
            primary_id=primary.id,
            secondary_id=primary.id,
            entities_repo=repo,
            relations_repo=RelationsRepo(conn),
            issues_repo=IssuesRepo(conn),
            actor="test:merge",
            commit_id="commit-1",
        )


def test_merge_different_actor_type_raises(conn: duckdb.DuckDBPyConnection) -> None:
    """Bucketing in find_merge_candidates already prevents this pair from
    being surfaced, but merge_entities is also callable from CLI/API
    where the caller could bypass the candidate list — so the mutation
    function defends the invariant too."""

    repo = EntitiesRepo(conn)
    a = _ent("急诊科", actor_type="provider")
    b = _ent("急诊科", actor_type="patient")
    repo.insert(a)
    repo.insert(b)
    with pytest.raises(ValueError, match="actor_type"):
        merge_entities(
            primary_id=a.id,
            secondary_id=b.id,
            entities_repo=repo,
            relations_repo=RelationsRepo(conn),
            issues_repo=IssuesRepo(conn),
            actor="test:merge",
            commit_id="commit-1",
        )


def test_merge_revisions_share_commit_id(conn: duckdb.DuckDBPyConnection) -> None:
    """All audit revisions emitted by one merge must carry the same
    commit_id so the UI groups them into a single timeline row instead
    of N exploded edits."""

    primary, secondary, repo = _setup_two(conn)
    third = _ent("第三方")
    repo.insert(third)
    rels = RelationsRepo(conn)
    rels.insert(_rel(secondary.id, third.id))

    cid = "commit-merge-1"
    merge_entities(
        primary_id=primary.id,
        secondary_id=secondary.id,
        entities_repo=repo,
        relations_repo=rels,
        issues_repo=IssuesRepo(conn),
        actor="test:merge",
        commit_id=cid,
    )

    revs = RevisionsRepo(conn).list_by_commit(cid)
    assert len(revs) >= 3  # primary aliases update + primary citations update + relation redirect + secondary soft_delete
    assert all(r.commit_id == cid for r in revs)
    # Sanity: secondary's soft_delete is in the batch
    soft_deletes = [r for r in revs if r.op == "soft_delete" and r.row_id == secondary.id]
    assert len(soft_deletes) == 1
