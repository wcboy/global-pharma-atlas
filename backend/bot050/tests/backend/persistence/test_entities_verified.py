"""EntitiesRepo.set_verified — A3b verification tri-tuple.

The tri-tuple (verified, verified_by, verified_at) is atomic:
verified=True → all three set; verified=False → all three cleared.
We never carry stale "approved by Alice in March" alongside False.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from bot050.persistence.ids import new_id
from bot050.persistence.models import Entity
from bot050.persistence.repositories.base import now
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.revisions import RevisionsRepo
from bot050.persistence.types import ActorType, CreatedVia

if TYPE_CHECKING:
    import duckdb


def _ent(label: str = "test-entity") -> Entity:
    ts = now()
    return Entity(
        id=new_id(),
        label=label,
        actor_type=ActorType.PAYER,
        created_via=CreatedVia.MANUAL,
        created_at=ts,
        updated_at=ts,
    )


def test_freshly_inserted_entity_defaults_unverified(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    e = _ent()
    repo.insert(e)
    fetched = repo.get(e.id)
    assert fetched.verified is False
    assert fetched.verified_by is None
    assert fetched.verified_at is None


def test_set_verified_true_fills_tri_tuple(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = EntitiesRepo(migrated_conn)
    e = _ent()
    repo.insert(e)
    repo.set_verified(e.id, verified=True, verified_by="reviewer-alice")
    fetched = repo.get(e.id)
    assert fetched.verified is True
    assert fetched.verified_by == "reviewer-alice"
    assert fetched.verified_at is not None


def test_set_verified_false_resets_tri_tuple(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    """Un-verifying must clear verified_by and verified_at — keeping
    `verified=False` with `verified_by="alice"` would be a contradiction."""
    repo = EntitiesRepo(migrated_conn)
    e = _ent()
    repo.insert(e)
    repo.set_verified(e.id, verified=True, verified_by="alice")
    repo.set_verified(e.id, verified=False)
    fetched = repo.get(e.id)
    assert fetched.verified is False
    assert fetched.verified_by is None
    assert fetched.verified_at is None


def test_set_verified_true_without_reviewer_raises(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(migrated_conn)
    e = _ent()
    repo.insert(e)
    with pytest.raises(ValueError, match="verified_by"):
        repo.set_verified(e.id, verified=True, verified_by=None)
    with pytest.raises(ValueError, match="verified_by"):
        repo.set_verified(e.id, verified=True, verified_by="   ")


def test_set_verified_writes_audit_revision(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    """Revision row must capture the before/after tri-tuple so the
    audit timeline shows who flipped verified and when."""
    repo = EntitiesRepo(migrated_conn)
    e = _ent()
    repo.insert(e)
    repo.set_verified(
        e.id,
        verified=True,
        verified_by="alice",
        actor="user",
        commit_id="cid-verify-1",
    )

    revs = RevisionsRepo(migrated_conn).list_by_commit("cid-verify-1")
    assert len(revs) == 1
    rev = revs[0]
    assert rev.row_id == e.id
    assert rev.op == "update"
    assert rev.before_json is not None
    assert rev.before_json["verified"] is False
    assert rev.after_json is not None
    assert rev.after_json["verified"] is True
    assert rev.after_json["verified_by"] == "alice"
