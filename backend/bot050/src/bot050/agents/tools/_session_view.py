"""Merge committed rows + this-session's drafts into the view the agent
should see when it reads.

Three operation classes are encoded in draft rows (see
`migrations/0014_draft_columns.sql`):

  - Tombstones (`draft_pending_delete=TRUE`): hide the row at
    `draft_replaces_id` from the agent's view.
  - Replacements (`draft_replaces_id` set, not pending delete): override
    the row at `draft_replaces_id` with the draft's content.
  - Pure additions (`draft_replaces_id IS NULL`): append.

This helper is generic over Pydantic models that have `id`,
`draft_replaces_id`, and `draft_pending_delete` fields — i.e. any model
that mixes in `DraftableMixin`.

Why merge in Python rather than via SQL: SQL would force one custom
view per repo and lose the per-row Pydantic typing. The merge happens at
read-tool granularity (a few hundred rows max per scene), so the cost is
negligible.
"""

from __future__ import annotations

from typing import Protocol, TypeVar


class _DraftableModel(Protocol):
    id: str
    draft_session_id: str | None
    draft_replaces_id: str | None
    draft_pending_delete: bool


T = TypeVar("T", bound=_DraftableModel)


def merge_session_view(committed: list[T], drafts: list[T]) -> list[T]:
    """Apply this-session's drafts on top of the committed list.

    `committed` MUST be the committed-only list (caller already filtered).
    `drafts` MUST be only this session's drafts (caller already filtered).

    Returned list preserves committed-row order; pure-add drafts are
    appended in their own creation order.
    """
    pending_deletes: set[str] = {
        d.draft_replaces_id  # type: ignore[misc]
        for d in drafts
        if d.draft_pending_delete and d.draft_replaces_id is not None
    }
    replacements: dict[str, T] = {
        d.draft_replaces_id: d  # type: ignore[misc]
        for d in drafts
        if d.draft_replaces_id is not None and not d.draft_pending_delete
    }
    pure_adds: list[T] = [
        d for d in drafts if d.draft_replaces_id is None and not d.draft_pending_delete
    ]

    out: list[T] = []
    for row in committed:
        if row.id in pending_deletes:
            continue
        if row.id in replacements:
            out.append(replacements[row.id])
        else:
            out.append(row)
    out.extend(pure_adds)
    return out
