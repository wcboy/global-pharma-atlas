"""find_merge_candidates — pairwise scan over alive entities returning
(primary, secondary, score) triples that an operator can confirm into
an actual merge."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from bot050.alignment.pairwise import is_fuzzy_match, pairwise_fuzzy_score
from bot050.persistence.ids import new_id
from bot050.persistence.models import Entity
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.types import CreatedVia, NodeKind
from bot050.services.entity_merge import find_merge_candidates

if TYPE_CHECKING:
    import duckdb


def _ent(label: str, *, actor_type: str = "doctor", aliases: list[str] | None = None) -> Entity:
    ts = datetime.now(tz=UTC)
    return Entity(
        id=new_id(),
        label=label,
        node_kind=NodeKind.ACTOR,
        actor_type=actor_type,
        aliases=aliases or [],
        created_via=CreatedVia.MANUAL,
        attributes={},
        extra={},
        tags=[],
        sub_entity_ids=[],
        secondary_actor_types=[],
        citations=[],
        created_at=ts,
        updated_at=ts,
    )


def test_pairwise_fuzzy_score_returns_0_100() -> None:
    assert pairwise_fuzzy_score("AAA", "AAA") == 100
    assert 0 <= pairwise_fuzzy_score("AAA", "BBB") <= 100


def test_pairwise_fuzzy_threshold_default_92() -> None:
    """Mirror EntityAligner._S2_FUZZY_THRESHOLD so retroactive merges
    use the same notion of "close enough" as ingest-time alignment.

    Note: rapidfuzz.token_sort_ratio defaults to whitespace tokens, so
    Chinese strings degrade to char-level Levenshtein. "国家卫健委员会"
    vs "国家卫生健康委员会" only scores ~87, which is below 92 — A2
    operators on Chinese-only graphs typically lower the threshold to
    ~80 (configurable via the find_merge_candidates kwarg). Tests below
    use English where token_sort gives the canonical 100/0 split."""

    # Exact same string → 100
    assert is_fuzzy_match("Pfizer Inc", "Pfizer Inc") is True
    # Same tokens reordered → still 100 with token_sort
    assert is_fuzzy_match("Inc Pfizer", "Pfizer Inc") is True
    # Truly different
    assert is_fuzzy_match("辉瑞制药", "拜耳") is False
    assert is_fuzzy_match("doctor", "hospital") is False


def test_find_merge_candidates_groups_by_actor_type(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    """Same labels but different actor_types must NOT be candidates —
    医生 is never a duplicate of 医院, even if labels collide."""

    repo = EntitiesRepo(conn)
    repo.insert(_ent("急诊科", actor_type="doctor"))
    repo.insert(_ent("急诊科", actor_type="hospital"))

    candidates = find_merge_candidates(repo)
    assert candidates == []


def test_find_merge_candidates_finds_close_duplicates(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    """Use the lowered threshold (80) since the default 92 won't fire on
    typical Chinese abbreviation pairs — see test_pairwise_fuzzy_*."""

    repo = EntitiesRepo(conn)
    a = _ent("国家卫生健康委员会")
    b = _ent("国家卫健委员会")
    c = _ent("中华人民共和国卫生部")  # different enough — should NOT match
    repo.insert(a)
    repo.insert(b)
    repo.insert(c)

    candidates = find_merge_candidates(repo, threshold=80)
    assert len(candidates) == 1
    pair = candidates[0]
    assert {pair.primary_id, pair.secondary_id} == {a.id, b.id}
    assert pair.score >= 80


def test_find_merge_candidates_threshold_override(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    """Overriding the threshold downward must surface more candidates."""

    repo = EntitiesRepo(conn)
    a = _ent("辉瑞")
    b = _ent("辉瑞中国")
    repo.insert(a)
    repo.insert(b)

    high = find_merge_candidates(repo, threshold=95)
    low = find_merge_candidates(repo, threshold=50)
    assert len(low) >= len(high)
    assert len(low) == 1


def test_find_merge_candidates_ignores_self_pairs(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = EntitiesRepo(conn)
    a = _ent("孤立实体")
    repo.insert(a)
    candidates = find_merge_candidates(repo)
    assert candidates == []


def test_find_merge_candidates_chooses_older_as_primary(
    conn: duckdb.DuckDBPyConnection,
) -> None:
    """Stable convention: the older row is the primary so the merge
    operator predictably preserves the long-lived id and aliases the
    newer one onto it. Otherwise UI would oscillate which row to show."""

    repo = EntitiesRepo(conn)
    older = _ent("国家卫生健康委员会")
    newer = _ent("国家卫健委员会")
    older.created_at = datetime(2024, 1, 1, tzinfo=UTC)
    newer.created_at = datetime(2025, 6, 1, tzinfo=UTC)
    repo.insert(older)
    repo.insert(newer)

    candidates = find_merge_candidates(repo, threshold=80)
    assert candidates[0].primary_id == older.id
    assert candidates[0].secondary_id == newer.id
