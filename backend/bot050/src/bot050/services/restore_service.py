"""Reset-to-commit rollback (Phase 2B).

Public entry point: :func:`restore_to_commit(conn, commit_id) -> RestoreResult`.

Algorithm
---------
Given a target ``commit_id``:

1. Resolve the commit row. 404 if missing; 400 if its ``scene_id`` is None
   — rollback is scoped to a single scene because entities are project-
   global and reverting them blindly would corrupt other scenes.
2. Find every revision whose ``scene_id`` matches the target's AND whose
   ``recorded_at`` is strictly later than the target's. Exclude
   ``actor LIKE 'system:restore:%'`` so re-rollback doesn't loop on a
   prior rollback's own audit revisions.
3. Walk the revisions newest → oldest. For each, reverse-apply:
     - ``op='insert'``       → soft-delete the row
     - ``op='update'``       → write ``before_json`` back into the row
     - ``op='commit_replace'``→ same as update
     - ``op='soft_delete'``  → restore the row from ``before_json``
                                (this also clears ``deleted_at``)
4. Allocate a new ``Commit(source='system_restore',
   actor='system:restore:<commit_id>')`` and emit one audit revision
   per reverse-applied operation, all bound to the new commit. The new
   commit also lands in the timeline so the user can re-restore /
   roll forward without losing trail.
5. The whole thing is wrapped in ``BEGIN ... COMMIT`` so partial
   failures roll back cleanly.

Out of scope for this iteration:

* Issues / solutions revisions are skipped (the existing audit hooks
  on those tables predate Phase 2A and don't always emit revisions —
  see ``docs/PHASE_D_FOLLOWUP_HANDOFF.md`` §2.4). The skipped count is
  surfaced in :class:`RestoreResult` so the UI can warn the user.

* Cross-scene revisions (``rev.scene_id != target.scene_id``) are
  filtered out before reverse-applying. We don't try to track them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from bot050.api.errors import BadRequestError
from bot050.api.errors import NotFoundError as ApiNotFound
from bot050.persistence.ids import new_id
from bot050.persistence.models import Commit
from bot050.persistence.repositories.base import (
    encode_json,
    now,
    record_revision,
)
from bot050.persistence.repositories.commits import CommitsRepo
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.revisions import RevisionsRepo
from bot050.services.citations import persist_citations

if TYPE_CHECKING:
    import duckdb

    from bot050.persistence.models import Revision


# Tables this service can restore. Mirrors which tables emit `commit_id`-
# tagged revisions (Phase 2A scope: entities/relations/groups). Anything
# else (issues, solutions, scene_memory) is currently skipped.
_RESTORABLE_TABLES = frozenset({"entities", "relations", "groups"})


@dataclass
class RestoreResult:
    commit_id: str
    """ID of the new system_restore commit that documents this rollback."""

    target_commit_id: str
    """The commit the scene was rolled back to."""

    reverted_count: int
    """How many revisions were reverse-applied."""

    skipped_count: int
    """Revisions that fell into a non-restorable table or had a None
    snapshot — surfaced so the UI can warn the user that the rollback
    isn't 100% complete."""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def restore_to_commit(
    conn: duckdb.DuckDBPyConnection,
    target_commit_id: str,
) -> RestoreResult:
    target = CommitsRepo(conn).get(target_commit_id)
    if target is None:
        raise ApiNotFound("COMMIT_NOT_FOUND", f"commit {target_commit_id!r} not found")
    if target.scene_id is None:
        raise BadRequestError(
            "COMMIT_NOT_RESTORABLE",
            "commit has no scene_id; rollback is scoped to a single scene",
        )

    revs = RevisionsRepo(conn).list_after_commit_for_scene(
        target.scene_id,
        target_commit_id=target_commit_id,
        target_recorded_at=target.recorded_at,
    )

    restore_commit_id = new_id()
    restore_actor = f"system:restore:{target_commit_id}"

    reverted = 0
    skipped = 0

    conn.execute("BEGIN")
    try:
        # Allocate the system_restore commit FIRST so audit revisions can
        # reference it as we reverse-apply.
        CommitsRepo(conn).insert(
            Commit(
                id=restore_commit_id,
                scene_id=target.scene_id,
                actor=restore_actor,
                message=None,
                source="system_restore",
                recorded_at=now(),
            )
        )

        for rev in revs:
            if rev.table_name not in _RESTORABLE_TABLES:
                skipped += 1
                continue
            try:
                changed = _reverse_apply(
                    conn,
                    rev,
                    restore_commit_id=restore_commit_id,
                    restore_actor=restore_actor,
                    scene_id=target.scene_id,
                )
            except _RowMissing:
                skipped += 1
                continue
            if changed:
                reverted += 1
            else:
                skipped += 1

        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return RestoreResult(
        commit_id=restore_commit_id,
        target_commit_id=target_commit_id,
        reverted_count=reverted,
        skipped_count=skipped,
    )


# ---------------------------------------------------------------------------
# Reverse-apply dispatch
# ---------------------------------------------------------------------------


class _RowMissing(Exception):
    """Raised when a revision points at a row that no longer exists.

    DuckDB's UPDATE matches zero rows in this case; we count the
    revision as skipped rather than failing the whole rollback."""


def _reverse_apply(
    conn: duckdb.DuckDBPyConnection,
    rev: Revision,
    *,
    restore_commit_id: str,
    restore_actor: str,
    scene_id: str,
) -> bool:
    """Reverse one revision. Returns True if a row was actually mutated.

    Audits the inverse op against the new system_restore commit so the
    timeline accumulates instead of rewriting history.
    """
    if rev.op == "insert":
        # The revision created the row. Reverse: soft-delete it.
        before_state = _snapshot_row(conn, rev.table_name, rev.row_id)
        if before_state is None:
            # Row gone (already restored / hard-deleted). Skip.
            return False
        if before_state.get("deleted_at") is not None:
            # Idempotent: row is already soft-deleted (a prior rollback
            # already undid this insert). No-op so re-runs don't pile up
            # redundant audit revisions.
            return False
        conn.execute(
            f"UPDATE {rev.table_name} SET deleted_at = ?, updated_at = ? "  # noqa: S608
            f"WHERE id = ?",
            [now(), now(), rev.row_id],
        )
        record_revision(
            conn,
            table=rev.table_name,
            row_id=rev.row_id,
            op="soft_delete",
            before=before_state,
            after=None,
            actor=restore_actor,
            scene_id=scene_id,
            commit_id=restore_commit_id,
        )
        return True

    if rev.op in ("update", "commit_replace", "soft_delete"):
        snapshot = rev.before_json
        if snapshot is None:
            # Audit didn't capture a snapshot — nothing to write back.
            return False
        if not _row_exists(conn, rev.table_name, rev.row_id):
            # The target row was hard-deleted at some point; there's
            # nothing to update. We could re-INSERT from snapshot, but
            # that risks FK violations — skip for now.
            raise _RowMissing
        before_state = _snapshot_row(conn, rev.table_name, rev.row_id)
        # Idempotent short-circuit: if the row's current state is already
        # the target snapshot (modulo updated_at), the rollback is a
        # no-op. Compare on the live columns we care about.
        if before_state is not None and _state_matches(snapshot, before_state):
            return False
        _write_snapshot(conn, rev.table_name, snapshot)
        record_revision(
            conn,
            table=rev.table_name,
            row_id=rev.row_id,
            op="update",
            before=before_state,
            after=snapshot,
            actor=restore_actor,
            scene_id=scene_id,
            commit_id=restore_commit_id,
        )
        return True

    # Unknown op — skip.
    return False


# ---------------------------------------------------------------------------
# Per-table snapshot read / write
# ---------------------------------------------------------------------------


# Fields that change every write (timestamps, draft markers); we ignore
# them when checking whether the row is "already in the target state".
_VOLATILE_FIELDS = frozenset(
    {"updated_at", "created_at", "draft_session_id", "draft_replaces_id", "draft_pending_delete"}
)


def _state_matches(target: dict[str, Any], current: dict[str, Any]) -> bool:
    """Are two row snapshots equivalent (ignoring write-time-only
    fields like ``updated_at``)? Used to short-circuit redundant
    rollback writes."""
    for k, v in target.items():
        if k in _VOLATILE_FIELDS:
            continue
        if current.get(k) != v:
            return False
    return True


def _row_exists(conn: duckdb.DuckDBPyConnection, table: str, row_id: str) -> bool:
    cur = conn.execute(
        f"SELECT 1 FROM {table} WHERE id = ?",  # noqa: S608 — table guarded by _RESTORABLE_TABLES
        [row_id],
    )
    return cur.fetchone() is not None


def _snapshot_row(
    conn: duckdb.DuckDBPyConnection, table: str, row_id: str
) -> dict[str, Any] | None:
    """Read the current row state and produce a JSON-safe dict mirroring
    what the audit hooks store in ``before_json`` / ``after_json``.

    Used as the ``before`` of the rollback's own audit revision so the
    timeline shows what the row looked like just before the restore."""
    if table == "entities":
        from bot050.persistence.repositories.entities import EntitiesRepo, _entity_audit_dict

        try:
            return _entity_audit_dict(EntitiesRepo(conn).get(row_id))
        except Exception:
            return None
    if table == "relations":
        from bot050.persistence.repositories.relations import RelationsRepo, _relation_audit_dict

        try:
            return _relation_audit_dict(RelationsRepo(conn).get(row_id))
        except Exception:
            return None
    if table == "groups":
        from bot050.persistence.repositories.groups import GroupsRepo, _group_audit_dict

        try:
            return _group_audit_dict(GroupsRepo(conn).get(row_id))
        except Exception:
            return None
    return None


def _write_snapshot(conn: duckdb.DuckDBPyConnection, table: str, snap: dict[str, Any]) -> None:
    """Apply a JSON-safe row snapshot back to the live table.

    Raw column-level UPDATEs are intentional — going through the repo's
    ``update`` would force us to re-validate every field combination
    (kind/actor_type, secondary types) when we already know the snapshot
    came from a row that did pass validation at write time.
    """
    if table == "entities":
        _restore_entity(conn, snap)
    elif table == "relations":
        _restore_relation(conn, snap)
    elif table == "groups":
        _restore_group(conn, snap)
    else:
        raise ValueError(f"unsupported restore table: {table!r}")


def _coerce_dt(v: Any) -> Any:
    """Audit JSON serializes datetimes to ISO-8601 strings; restore them."""
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v)
        except ValueError:
            return v
    return v


def _restore_entity(conn: duckdb.DuckDBPyConnection, snap: dict[str, Any]) -> None:
    conn.execute(
        """
        UPDATE entities SET
          label = ?, node_kind = ?, actor_type = ?, description_short = ?,
          aliases = ?, schema_version = ?,
          attributes = ?::JSON, tags = ?, extra = ?::JSON,
          sub_entity_ids = ?, secondary_actor_types = ?,
          deleted_at = ?, updated_at = ?
        WHERE id = ?
        """,
        [
            snap.get("label"),
            snap.get("node_kind"),
            snap.get("actor_type"),
            snap.get("description_short"),
            snap.get("aliases") or [],
            snap.get("schema_version") or 1,
            encode_json(snap.get("attributes") or {}),
            snap.get("tags") or [],
            encode_json(snap.get("extra") or {}),
            snap.get("sub_entity_ids") or [],
            snap.get("secondary_actor_types") or [],
            _coerce_dt(snap.get("deleted_at")),
            now(),
            snap["id"],
        ],
    )
    persist_citations(EntitiesRepo(conn), snap["id"], snap.get("citations") or [])


def _restore_relation(conn: duckdb.DuckDBPyConnection, snap: dict[str, Any]) -> None:
    conn.execute(
        """
        UPDATE relations SET
          src_id = ?, dst_id = ?, scene_ids = ?,
          label = ?, interaction_type = ?, direction = ?,
          description_short = ?, schema_version = ?,
          attributes = ?::JSON, tags = ?, extra = ?::JSON,
          deleted_at = ?, updated_at = ?
        WHERE id = ?
        """,
        [
            snap.get("src_id"),
            snap.get("dst_id"),
            snap.get("scene_ids") or [],
            snap.get("label"),
            snap.get("interaction_type"),
            snap.get("direction"),
            snap.get("description_short"),
            snap.get("schema_version") or 1,
            encode_json(snap.get("attributes") or {}),
            snap.get("tags") or [],
            encode_json(snap.get("extra") or {}),
            _coerce_dt(snap.get("deleted_at")),
            now(),
            snap["id"],
        ],
    )
    persist_citations(RelationsRepo(conn), snap["id"], snap.get("citations") or [])


def _restore_group(conn: duckdb.DuckDBPyConnection, snap: dict[str, Any]) -> None:
    conn.execute(
        """
        UPDATE groups SET
          label = ?, member_node_ids = ?, scene_ids = ?,
          description = ?, semantic_type = ?, source_refs = ?,
          schema_version = ?,
          attributes = ?::JSON, tags = ?, extra = ?::JSON,
          deleted_at = ?, updated_at = ?
        WHERE id = ?
        """,
        [
            snap.get("label"),
            snap.get("member_node_ids") or [],
            snap.get("scene_ids") or [],
            snap.get("description"),
            snap.get("semantic_type"),
            snap.get("source_refs") or [],
            snap.get("schema_version") or 1,
            encode_json(snap.get("attributes") or {}),
            snap.get("tags") or [],
            encode_json(snap.get("extra") or {}),
            _coerce_dt(snap.get("deleted_at")),
            now(),
            snap["id"],
        ],
    )
