"""Test ActorTypesRepo: builtin reads, custom CRUD, deletion guard."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from bot050.persistence.repositories.actor_types import ActorTypesRepo
from bot050.persistence.repositories.base import NotFoundError

if TYPE_CHECKING:
    import duckdb


def test_list_returns_twelve_actor_types_after_migration(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    """7 originals (0011) + 4 added in 0022 (Slice J) + 1 in 0027 (Slice O).
    After 0030, instrument/platform are demoted to non-builtin (NodeKind
    refactor) so only 10 are still builtin."""
    repo = ActorTypesRepo(migrated_conn)
    rows = repo.list_all()
    assert len(rows) == 12
    keys = {r.type_key for r in rows}
    assert {"platform", "association", "charity", "instrument", "media"}.issubset(keys)
    builtin_keys = {r.type_key for r in rows if r.is_builtin}
    assert "instrument" not in builtin_keys
    assert "platform" not in builtin_keys
    assert len(builtin_keys) == 10


def test_slice_j_actor_types_keep_chinese_display_names(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = ActorTypesRepo(migrated_conn)
    # platform / instrument keep their colors and display names even
    # though they're now is_builtin=FALSE post-0030.
    assert repo.get("platform").display_name == "数字平台"
    assert repo.get("association").display_name == "行业协会"
    assert repo.get("charity").display_name == "慈善公益"
    assert repo.get("instrument").display_name == "政策工具"


def test_slice_o_media_actor_type(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = ActorTypesRepo(migrated_conn)
    media = repo.get("media")
    assert media.display_name == "新闻媒体"
    assert media.default_color == "#dc2626"
    assert media.is_builtin is True


def test_get_by_key_returns_builtin(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = ActorTypesRepo(migrated_conn)
    row = repo.get("government")
    assert row.display_name == "政府/监管"


def test_get_by_unknown_key_raises_not_found(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = ActorTypesRepo(migrated_conn)
    with pytest.raises(NotFoundError):
        repo.get("custom:nonexistent")


def test_insert_custom_actor_type(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = ActorTypesRepo(migrated_conn)
    repo.insert_custom(
        type_key="custom:academic",
        display_name="学术机构",
        default_color="#5470c6",
        default_shape="rect",
    )
    fetched = repo.get("custom:academic")
    assert fetched.is_builtin is False
    assert fetched.display_name == "学术机构"


def test_delete_custom_actor_type_succeeds(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = ActorTypesRepo(migrated_conn)
    repo.insert_custom(type_key="custom:foo", display_name="Foo")
    repo.delete_custom("custom:foo")
    with pytest.raises(NotFoundError):
        repo.get("custom:foo")


def test_delete_builtin_is_rejected(migrated_conn: duckdb.DuckDBPyConnection) -> None:
    repo = ActorTypesRepo(migrated_conn)
    with pytest.raises(ValueError):
        repo.delete_custom("government")


def test_insert_custom_must_use_custom_prefix(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = ActorTypesRepo(migrated_conn)
    with pytest.raises(ValueError):
        repo.insert_custom(type_key="brand_new", display_name="x")


def test_insert_custom_persists_attributes_and_extra(
    migrated_conn: duckdb.DuckDBPyConnection,
) -> None:
    repo = ActorTypesRepo(migrated_conn)
    repo.insert_custom(
        type_key="custom:tpa",
        display_name="第三方支付管理",
        default_color="#aabbcc",
        attributes={"locale": "zh-CN", "category": "finance"},
        extra={"icon": "wallet"},
    )
    fetched = repo.get("custom:tpa")
    assert fetched.attributes == {"locale": "zh-CN", "category": "finance"}
    assert fetched.extra == {"icon": "wallet"}
