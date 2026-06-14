"""Shared helpers for the repository layer.

DuckDB returns JSON columns as JSON-encoded strings via the Python driver.
List columns (VARCHAR[]) come back as Python lists already; no conversion
needed for those. Timestamps come back as datetime objects.

`row_to_dict` zips column names with row tuples and decodes any JSON
columns named in `json_fields` so that repo subclasses can pass the dict
straight to a pydantic model.

The agent draft sandbox helpers (`list_session_drafts`, `commit_session_drafts`,
`discard_session_drafts`) live here too — they are table-agnostic and DRY
the same four SQL operations across entities/relations/groups/issues/solutions.

`record_revision` + `serialize_for_audit` (Phase C Slice F.2) are the audit
log hooks called by repo write methods when a non-None `actor` is supplied.
A None `actor` means the caller opted out of auditing (default for tests
and for low-level paths the audit log doesn't care about).
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import duckdb


def encode_json(value: Any) -> str:
    """Serialize a Python dict/list/None to a JSON string for DuckDB JSON columns."""
    return json.dumps(value if value is not None else None, ensure_ascii=False)


def decode_json(raw: str | None, default: Any) -> Any:
    if raw is None:
        return default
    return json.loads(raw)


def row_to_dict(
    cursor: duckdb.DuckDBPyConnection,
    row: tuple[Any, ...],
    json_fields: tuple[str, ...] = (),
    json_field_defaults: dict[str, Any] | None = None,
) -> dict[str, Any]:
    columns = [d[0] for d in cursor.description]
    record = dict(zip(columns, row, strict=True))
    defaults = json_field_defaults or {}
    for field in json_fields:
        if field in record:
            record[field] = decode_json(record[field], defaults.get(field, {}))
    return record


def now() -> datetime:
    return datetime.utcnow()


# Hardcoded set of tables that carry the draft sandbox columns. Used both as
# a guard against caller typos and (more importantly) as documentation: only
# these tables have draft_session_id / draft_replaces_id / draft_pending_delete.
_DRAFTABLE_TABLES = frozenset(
    {"entities", "relations", "groups", "issues", "solutions", "evidence_facts"}
)


def _assert_draftable(table: str) -> None:
    if table not in _DRAFTABLE_TABLES:
        raise ValueError(
            f"table {table!r} is not draftable; expected one of {sorted(_DRAFTABLE_TABLES)}"
        )


def list_session_drafts(
    conn: duckdb.DuckDBPyConnection, table: str, session_id: str
) -> tuple[duckdb.DuckDBPyConnection, list[tuple[Any, ...]]]:
    """Return (cursor, rows) for every draft row a session owns.

    Caller hydrates rows into models. Cursor's description carries column
    names for `row_to_dict`.
    """
    _assert_draftable(table)
    cur = conn.execute(
        f"SELECT * FROM {table} WHERE draft_session_id = ? ORDER BY created_at",  # noqa: S608
        [session_id],
    )
    return cur, cur.fetchall()


def commit_session_drafts(
    conn: duckdb.DuckDBPyConnection,
    table: str,
    copy_fields: tuple[str, ...],
    session_id: str,
    *,
    actor: str | None = None,
    scene_id: str | None = None,
    audit_json_fields: tuple[str, ...] = (),
    audit_json_defaults: dict[str, Any] | None = None,
    commit_id: str | None = None,
) -> dict[str, int]:
    """Apply every draft a session owns. Returns {added, replaced, deleted}.

    Three operation classes are processed in fixed order:

      1. Tombstones (draft_pending_delete=TRUE) → soft-delete the row at
         draft_replaces_id, then drop the tombstone draft.
      2. Replacements (draft_replaces_id NOT NULL, pending_delete=FALSE) →
         copy `copy_fields` from draft onto the original row identified by
         draft_replaces_id, refresh updated_at, then drop the draft row.
      3. Additions (draft_replaces_id IS NULL) → clear draft_session_id so
         the row becomes live.

    Counts are computed before any mutation so callers can report what was
    applied.

    Audit (Phase C Slice F.2): when `actor` is provided, emit one revision
    per affected row before the corresponding mutation. `op` codes:
    - tombstones      → 'soft_delete' (before=original, after=None)
    - replacements    → 'commit_replace' (before=original, after=draft)
    - pure additions  → 'insert' (before=None, after=draft)
    `audit_json_fields` / `audit_json_defaults` mirror the table's row_to_dict
    JSON columns so snapshots carry decoded dicts, not JSON strings.
    """
    _assert_draftable(table)
    audit_enabled = actor is not None
    audit_defaults = audit_json_defaults or {}

    # Snapshot rows BEFORE mutation when auditing. Three independent reads
    # (rather than self-joins with duplicate column names) keep row_to_dict
    # straightforward.
    tombstone_originals: list[dict[str, Any]] = []
    replacement_originals_by_id: dict[str, dict[str, Any]] = {}
    replacement_drafts: list[dict[str, Any]] = []
    addition_drafts: list[dict[str, Any]] = []
    if audit_enabled:
        cur = conn.execute(
            f"""
            SELECT orig.* FROM {table} AS orig
            JOIN {table} AS draft ON orig.id = draft.draft_replaces_id
            WHERE draft.draft_session_id = ?
              AND draft.draft_pending_delete = TRUE
            """,  # noqa: S608
            [session_id],
        )
        tombstone_originals = [
            serialize_for_audit(row_to_dict(cur, r, audit_json_fields, audit_defaults))
            for r in cur.fetchall()
        ]

        cur = conn.execute(
            f"""
            SELECT orig.* FROM {table} AS orig
            JOIN {table} AS draft ON orig.id = draft.draft_replaces_id
            WHERE draft.draft_session_id = ?
              AND draft.draft_replaces_id IS NOT NULL
              AND draft.draft_pending_delete = FALSE
            """,  # noqa: S608
            [session_id],
        )
        for r in cur.fetchall():
            d = serialize_for_audit(row_to_dict(cur, r, audit_json_fields, audit_defaults))
            replacement_originals_by_id[d["id"]] = d

        cur = conn.execute(
            f"""
            SELECT * FROM {table}
            WHERE draft_session_id = ?
              AND draft_replaces_id IS NOT NULL
              AND draft_pending_delete = FALSE
            """,  # noqa: S608
            [session_id],
        )
        replacement_drafts = [
            serialize_for_audit(row_to_dict(cur, r, audit_json_fields, audit_defaults))
            for r in cur.fetchall()
        ]

        cur = conn.execute(
            f"""
            SELECT * FROM {table}
            WHERE draft_session_id = ?
              AND draft_replaces_id IS NULL
              AND draft_pending_delete = FALSE
            """,  # noqa: S608
            [session_id],
        )
        addition_drafts = [
            serialize_for_audit(row_to_dict(cur, r, audit_json_fields, audit_defaults))
            for r in cur.fetchall()
        ]

    ts = now()
    counts = conn.execute(
        f"""
        SELECT
          SUM(CASE WHEN draft_replaces_id IS NULL AND NOT draft_pending_delete THEN 1 ELSE 0 END) AS adds,
          SUM(CASE WHEN draft_replaces_id IS NOT NULL AND NOT draft_pending_delete THEN 1 ELSE 0 END) AS replaces,
          SUM(CASE WHEN draft_pending_delete THEN 1 ELSE 0 END) AS deletes
        FROM {table} WHERE draft_session_id = ?
        """,  # noqa: S608
        [session_id],
    ).fetchone()
    n_added = int(counts[0] or 0)
    n_replaced = int(counts[1] or 0)
    n_deleted = int(counts[2] or 0)

    # 1. Tombstones — soft-delete the original, then drop the tombstone draft.
    conn.execute(
        f"""
        UPDATE {table} SET deleted_at = ?, updated_at = ?
        WHERE id IN (
          SELECT draft_replaces_id FROM {table}
          WHERE draft_session_id = ? AND draft_pending_delete = TRUE
        )
        """,  # noqa: S608
        [ts, ts, session_id],
    )
    conn.execute(
        f"DELETE FROM {table} WHERE draft_session_id = ? AND draft_pending_delete = TRUE",  # noqa: S608
        [session_id],
    )

    # 2. Replacements — copy fields from draft onto original.
    if copy_fields:
        set_clause = ", ".join(f"{c} = draft.{c}" for c in copy_fields)
        conn.execute(
            f"""
            UPDATE {table} AS orig
            SET {set_clause}, updated_at = ?
            FROM {table} AS draft
            WHERE draft.draft_session_id = ?
              AND draft.draft_replaces_id IS NOT NULL
              AND draft.draft_pending_delete = FALSE
              AND orig.id = draft.draft_replaces_id
            """,  # noqa: S608
            [ts, session_id],
        )
        conn.execute(
            f"""
            DELETE FROM {table}
            WHERE draft_session_id = ?
              AND draft_replaces_id IS NOT NULL
              AND draft_pending_delete = FALSE
            """,  # noqa: S608
            [session_id],
        )

    # 3. Pure additions — flip the visibility bit.
    conn.execute(
        f"""
        UPDATE {table}
        SET draft_session_id = NULL, updated_at = ?
        WHERE draft_session_id = ?
          AND draft_replaces_id IS NULL
          AND draft_pending_delete = FALSE
        """,  # noqa: S608
        [ts, session_id],
    )

    # Emit audit revisions AFTER all mutations so the snapshots reflect
    # the user's intent (tombstone-original = pre-delete; replacement
    # before/after; addition's after = the draft contents pre-promotion).
    # Order mirrors the mutation order for readability.
    if audit_enabled:
        for orig in tombstone_originals:
            record_revision(
                conn,
                table=table,
                row_id=orig["id"],
                op="soft_delete",
                before=orig,
                after=None,
                actor=actor,  # type: ignore[arg-type]
                scene_id=scene_id,
                commit_id=commit_id,
            )
        for draft in replacement_drafts:
            orig_id = draft["draft_replaces_id"]
            record_revision(
                conn,
                table=table,
                row_id=orig_id,
                op="commit_replace",
                before=replacement_originals_by_id.get(orig_id),
                after=draft,
                actor=actor,  # type: ignore[arg-type]
                scene_id=scene_id,
                commit_id=commit_id,
            )
        for added in addition_drafts:
            record_revision(
                conn,
                table=table,
                row_id=added["id"],
                op="insert",
                before=None,
                after=added,
                actor=actor,  # type: ignore[arg-type]
                scene_id=scene_id,
                commit_id=commit_id,
            )

    return {"added": n_added, "replaced": n_replaced, "deleted": n_deleted}


def discard_session_drafts(conn: duckdb.DuckDBPyConnection, table: str, session_id: str) -> int:
    """Drop every draft row a session owns. Originals are untouched because
    copy-on-write never mutates them in place. Returns count of rows dropped.
    """
    _assert_draftable(table)
    n = int(
        conn.execute(
            f"SELECT count(*) FROM {table} WHERE draft_session_id = ?",  # noqa: S608
            [session_id],
        ).fetchone()[0]
    )
    conn.execute(
        f"DELETE FROM {table} WHERE draft_session_id = ?",  # noqa: S608
        [session_id],
    )
    return n


class RepoError(Exception):
    """Base class for repository-level errors."""


class NotFoundError(RepoError):
    pass


# --- Audit log helpers (Phase C Slice F.2) ----------------------------------


def serialize_for_audit(d: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe copy of a row/model dict for revision storage.

    - datetime values become ISO-8601 strings (json.dumps can't serialize
      datetime objects directly).
    - bytes values are dropped — the only bytes column today is
      `embedding`, which carries no human audit value and would bloat
      every revision row.
    - All other scalar/list/dict values are kept as-is. Upstream
      validation (Pydantic) guarantees nested values are JSON-safe.
    """
    out: dict[str, Any] = {}
    for k, v in d.items():
        if isinstance(v, bytes):
            continue
        if isinstance(v, datetime):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def record_revision(
    conn: duckdb.DuckDBPyConnection,
    *,
    table: str,
    row_id: str,
    op: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    actor: str,
    scene_id: str | None,
    commit_id: str | None = None,
) -> None:
    """Append one row to `revisions`. Called by repo write methods when
    the caller has supplied an `actor` (i.e. opted into auditing).

    `commit_id` (Phase 1 of the commit-style history feature) groups
    multiple revisions that landed atomically — set by call sites that
    allocate a batch ID (currently agent commit_drafts). Single manual
    edits leave it None and surface as standalone entries in the
    unified timeline.

    Imports live inside the function to keep `base.py` free of top-level
    references to the model / id / repo modules — those modules import
    helpers from here, and we don't want even a one-way coupling at
    import time."""
    from bot050.persistence.ids import new_id
    from bot050.persistence.models import Revision
    from bot050.persistence.repositories.revisions import RevisionsRepo

    rev = Revision(
        id=new_id(),
        table_name=table,
        row_id=row_id,
        op=op,
        before_json=before,
        after_json=after,
        actor=actor,
        scene_id=scene_id,
        commit_id=commit_id,
        recorded_at=now(),
    )
    RevisionsRepo(conn).insert(rev)
