"""Tests for Scene API DTOs."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from bot050.api.schemas.scenes import (
    SceneCreate,
    SceneRead,
    SceneUpdate,
    SceneWithCounts,
)


def test_scene_create_requires_name() -> None:
    with pytest.raises(ValidationError):
        SceneCreate()  # type: ignore[call-arg]


def test_scene_create_strips_name() -> None:
    s = SceneCreate(name="  商保支付  ")
    assert s.name == "商保支付"


def test_scene_create_rejects_blank_name() -> None:
    with pytest.raises(ValidationError):
        SceneCreate(name="   ")


def test_scene_update_all_optional() -> None:
    s = SceneUpdate()
    assert s.name is None
    assert s.description is None


def test_scene_read_round_trip() -> None:
    now = datetime.now(tz=UTC)
    s = SceneRead(
        id="01",
        name="x",
        description=None,
        attributes={},
        tags=[],
        extra={},
        schema_version=1,
        created_at=now,
        updated_at=now,
    )
    assert s.model_dump()["id"] == "01"


def test_scene_with_counts_includes_counts() -> None:
    now = datetime.now(tz=UTC)
    s = SceneWithCounts(
        id="01",
        name="x",
        description=None,
        attributes={},
        tags=[],
        extra={},
        schema_version=1,
        created_at=now,
        updated_at=now,
        entity_count=3,
        relation_count=5,
    )
    assert s.entity_count == 3
    assert s.relation_count == 5
