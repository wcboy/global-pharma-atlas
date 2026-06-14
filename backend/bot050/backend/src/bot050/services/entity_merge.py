"""Retroactive entity merge — A2.

Two-step semi-automatic flow:

1. `find_merge_candidates` does a pairwise scan over alive entities
   (committed, not drafts), bucketed by actor_type so a `doctor` is
   never proposed as a duplicate of a `hospital`. Returns scored
   candidates the operator can review in the UI.

2. `merge_entities` (next commit) is the destructive operation that
   actually folds secondary into primary, redirecting relations and
   issue anchors and soft-deleting secondary.

The split exists because fuzzy ≥ threshold is *suggestive*, not
authoritative — "国家卫健委" vs "国家卫生健康委员会" is a real merge,
but "中国医学科学院" vs "中国科学院医学部" is two distinct institutions
that would also score 95+. Leaving the commit step to a human is the
core invariant of the "semi-auto" name.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from typing import TYPE_CHECKING

from bot050.alignment.pairwise import DEFAULT_FUZZY_THRESHOLD, pairwise_fuzzy_score
from bot050.persistence.repositories.base import (
    now,
    record_revision,
    serialize_for_audit,
)
from bot050.services.citations import persist_citations

if TYPE_CHECKING:
    import duckdb

    from bot050.persistence.models import Citation, Entity
    from bot050.persistence.repositories.entities import EntitiesRepo
    from bot050.persistence.repositories.issues import IssuesRepo
    from bot050.persistence.repositories.relations import RelationsRepo


@dataclass(frozen=True)
class MergeCandidate:
    """One proposed merge pair. `primary_id` is always the *older* row;
    UI/operator can flip if needed but stable convention prevents the
    candidate list from oscillating between sessions."""

    primary_id: str
    secondary_id: str
    primary_label: str
    secondary_label: str
    score: float
    actor_type: str


def find_merge_candidates(
    repo: EntitiesRepo,
    *,
    threshold: int = DEFAULT_FUZZY_THRESHOLD,
) -> list[MergeCandidate]:
    entities = repo.list_alive()

    by_type: dict[str, list[Entity]] = defaultdict(list)
    for e in entities:
        by_type[e.actor_type].append(e)

    candidates: list[MergeCandidate] = []
    for actor_type, bucket in by_type.items():
        for a, b in combinations(bucket, 2):
            score = pairwise_fuzzy_score(a.label, b.label)
            if score < threshold:
                continue
            primary, secondary = (a, b) if a.created_at <= b.created_at else (b, a)
            candidates.append(
                MergeCandidate(
                    primary_id=primary.id,
                    secondary_id=secondary.id,
                    primary_label=primary.label,
                    secondary_label=secondary.label,
                    score=score,
                    actor_type=actor_type,
                )
            )

    return sorted(candidates, key=lambda c: -c.score)


@dataclass(frozen=True)
class MergeResult:
    """Effect summary returned by `merge_entities` (also serves as the
    dry-run preview payload — same shape, just nothing was written).

    `relations_redirected` / `issues_swapped` count rows touched, not
    endpoints — a relation with src==secondary AND dst==secondary
    (self-loop on the dead row, rare but possible) counts as 1.
    """

    primary_id: str
    secondary_id: str
    added_aliases: list[str]
    merged_citation_count: int
    relations_redirected: int
    issues_swapped: int
    dry_run: bool


def _citation_key(c: Citation) -> tuple[str, str, int | None, int | None, str | None]:
    """Identity tuple for dedup. Two citations referencing the same doc
    span are considered the same fact even if produced by different
    extraction passes."""
    return (c.doc_id, c.snippet, c.offset_start, c.offset_end, c.note)


def merge_entities(
    *,
    primary_id: str,
    secondary_id: str,
    entities_repo: EntitiesRepo,
    relations_repo: RelationsRepo,
    issues_repo: IssuesRepo,
    actor: str,
    commit_id: str,
    dry_run: bool = False,
) -> MergeResult:
    """Fold ``secondary`` into ``primary``, redirecting all references.

    Invariants applied (in order):
      1. primary.aliases ∪= {secondary.label} ∪ secondary.aliases  (dedup, preserve order)
      2. primary.citations ∪= secondary.citations                  (dedup by _citation_key)
      3. relations.src_id == secondary → primary
      4. relations.dst_id == secondary → primary
      5. issues.anchored_entity_ids: secondary → primary           (dedup, preserve order)
      6. secondary soft_delete

    All audit revisions emitted by this function share ``commit_id`` so
    the timeline groups the fan-out as one logical edit. Caller is
    responsible for allocating the commit (typically via
    ``make_manual_commit``).

    ``dry_run=True`` computes deltas (for UI preview) but writes nothing.

    Guards:
      * ``primary_id == secondary_id`` → ValueError (no self-merge).
      * ``primary.actor_type != secondary.actor_type`` → ValueError.
        ``find_merge_candidates`` already buckets by actor_type, but
        this function is also reachable from API/CLI where the caller
        could bypass the candidate list — so the mutation defends the
        invariant too.
    """
    if primary_id == secondary_id:
        raise ValueError("cannot merge entity with self")

    primary = entities_repo.get(primary_id)
    secondary = entities_repo.get(secondary_id)

    if primary.actor_type != secondary.actor_type:
        raise ValueError(
            f"actor_type mismatch: primary={primary.actor_type!r}, "
            f"secondary={secondary.actor_type!r}; cross-type merge not allowed"
        )

    # --- Compute deltas. Same path for dry_run and real run so the
    #     preview matches the eventual effect exactly. ---
    existing_alias_or_label: set[str] = set(primary.aliases) | {primary.label}
    added_aliases: list[str] = []
    new_aliases: list[str] = list(primary.aliases)
    for candidate in [secondary.label, *secondary.aliases]:
        if candidate in existing_alias_or_label:
            continue
        existing_alias_or_label.add(candidate)
        added_aliases.append(candidate)
        new_aliases.append(candidate)

    primary_citation_keys: set[tuple[str, str, int | None, int | None, str | None]] = {
        _citation_key(c) for c in primary.citations
    }
    new_citations: list[Citation] = list(primary.citations)
    merged_citation_count = 0
    for c in secondary.citations:
        key = _citation_key(c)
        if key in primary_citation_keys:
            continue
        primary_citation_keys.add(key)
        new_citations.append(c)
        merged_citation_count += 1

    conn = entities_repo.conn
    relations_redirected = int(
        conn.execute(
            "SELECT count(*) FROM relations "
            "WHERE (src_id = ? OR dst_id = ?) "
            "AND deleted_at IS NULL AND draft_session_id IS NULL",
            [secondary_id, secondary_id],
        ).fetchone()[0]
    )
    issues_swapped = int(
        conn.execute(
            "SELECT count(*) FROM issues "
            "WHERE list_contains(anchored_entity_ids, ?) "
            "AND deleted_at IS NULL AND draft_session_id IS NULL",
            [secondary_id],
        ).fetchone()[0]
    )

    if dry_run:
        return MergeResult(
            primary_id=primary_id,
            secondary_id=secondary_id,
            added_aliases=added_aliases,
            merged_citation_count=merged_citation_count,
            relations_redirected=relations_redirected,
            issues_swapped=issues_swapped,
            dry_run=True,
        )

    # --- Apply mutations in order. ---

    # 1. Primary aliases — single revision via EntitiesRepo.update (audits).
    if added_aliases:
        entities_repo.update(
            primary_id,
            aliases=new_aliases,
            actor=actor,
            commit_id=commit_id,
        )

    # 2. Primary citations — separate revision (citations live in their
    #    own update path, see services/citations.py).
    if merged_citation_count:
        persist_citations(
            entities_repo,
            primary_id,
            new_citations,
            actor=actor,
            commit_id=commit_id,
        )

    # 3. Relations: read affected rows for audit, redirect endpoints, audit.
    _redirect_relations(
        conn,
        secondary_id=secondary_id,
        primary_id=primary_id,
        actor=actor,
        commit_id=commit_id,
        relations_repo=relations_repo,
    )

    # 4. Issues: same pattern, but the swap is per-row in Python to dedupe
    #    + preserve order (DuckDB list_distinct doesn't preserve order).
    _swap_issue_anchors(
        conn,
        secondary_id=secondary_id,
        primary_id=primary_id,
        actor=actor,
        commit_id=commit_id,
        issues_repo=issues_repo,
    )

    # 5. Tombstone the secondary — final audit row for this commit.
    entities_repo.soft_delete(
        secondary_id,
        actor=actor,
        commit_id=commit_id,
    )

    return MergeResult(
        primary_id=primary_id,
        secondary_id=secondary_id,
        added_aliases=added_aliases,
        merged_citation_count=merged_citation_count,
        relations_redirected=relations_redirected,
        issues_swapped=issues_swapped,
        dry_run=False,
    )


def _redirect_relations(
    conn: duckdb.DuckDBPyConnection,
    *,
    secondary_id: str,
    primary_id: str,
    actor: str,
    commit_id: str,
    relations_repo: RelationsRepo,
) -> None:
    affected_ids = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM relations "
            "WHERE (src_id = ? OR dst_id = ?) "
            "AND deleted_at IS NULL AND draft_session_id IS NULL",
            [secondary_id, secondary_id],
        ).fetchall()
    ]
    if not affected_ids:
        return

    before_snaps = {rid: relations_repo.get(rid) for rid in affected_ids}

    ts = now()
    conn.execute(
        """
        UPDATE relations
        SET src_id = CASE WHEN src_id = ? THEN ? ELSE src_id END,
            dst_id = CASE WHEN dst_id = ? THEN ? ELSE dst_id END,
            updated_at = ?
        WHERE (src_id = ? OR dst_id = ?)
          AND deleted_at IS NULL
          AND draft_session_id IS NULL
        """,
        [secondary_id, primary_id, secondary_id, primary_id, ts, secondary_id, secondary_id],
    )

    for rid in affected_ids:
        before = before_snaps[rid]
        after = relations_repo.get(rid)
        record_revision(
            conn,
            table="relations",
            row_id=rid,
            op="update",
            before=serialize_for_audit(before.model_dump(mode="json")),
            after=serialize_for_audit(after.model_dump(mode="json")),
            actor=actor,
            scene_id=before.scene_ids[0] if before.scene_ids else None,
            commit_id=commit_id,
        )


def _swap_issue_anchors(
    conn: duckdb.DuckDBPyConnection,
    *,
    secondary_id: str,
    primary_id: str,
    actor: str,
    commit_id: str,
    issues_repo: IssuesRepo,
) -> None:
    affected_ids = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM issues "
            "WHERE list_contains(anchored_entity_ids, ?) "
            "AND deleted_at IS NULL AND draft_session_id IS NULL",
            [secondary_id],
        ).fetchall()
    ]

    for iid in affected_ids:
        issue = issues_repo.get(iid)
        before_dump = serialize_for_audit(issue.model_dump(mode="json"))

        seen: set[str] = set()
        new_anchors: list[str] = []
        for eid in issue.anchored_entity_ids:
            target = primary_id if eid == secondary_id else eid
            if target in seen:
                continue
            seen.add(target)
            new_anchors.append(target)

        # IssuesRepo.update doesn't accept actor/audit, so go direct.
        conn.execute(
            "UPDATE issues SET anchored_entity_ids = ?, updated_at = ? WHERE id = ?",
            [new_anchors, now(), iid],
        )
        after = issues_repo.get(iid)
        record_revision(
            conn,
            table="issues",
            row_id=iid,
            op="update",
            before=before_dump,
            after=serialize_for_audit(after.model_dump(mode="json")),
            actor=actor,
            scene_id=issue.scene_id,
            commit_id=commit_id,
        )
