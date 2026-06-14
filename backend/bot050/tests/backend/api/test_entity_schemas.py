"""Tests for Entity API DTOs."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from bot050.api.schemas.entities import EntityCreate, EntityRead, EntityUpdate
from bot050.persistence.types import ActorType, CreatedVia


def test_entity_create_required_fields() -> None:
    e = EntityCreate(label="甲", actor_type=ActorType.PAYER, created_via=CreatedVia.MANUAL)
    assert e.label == "甲"
    assert e.aliases == []


def test_entity_create_strips_label() -> None:
    e = EntityCreate(label="  甲  ", actor_type=ActorType.PAYER, created_via=CreatedVia.MANUAL)
    assert e.label == "甲"


def test_entity_create_rejects_blank_label() -> None:
    with pytest.raises(ValidationError):
        EntityCreate(label="   ", actor_type=ActorType.PAYER, created_via=CreatedVia.MANUAL)


def test_entity_create_accepts_any_actor_type_string() -> None:
    """M2.5: EntityCreate.actor_type is a free-form str; registration
    enforcement moved to the route layer (ACTOR_TYPE_NOT_FOUND)."""
    e = EntityCreate(
        label="x",
        actor_type="custom:tpa",
        created_via=CreatedVia.MANUAL,
    )
    assert e.actor_type == "custom:tpa"


def test_entity_create_rejects_source_refs_input() -> None:
    with pytest.raises(ValidationError):
        EntityCreate(
            label="x",
            actor_type="custom:tpa",
            created_via=CreatedVia.MANUAL,
            source_refs=["legacy-doc"],
        )


def test_entity_update_all_optional() -> None:
    EntityUpdate()  # no error


def test_entity_read_omits_embedding() -> None:
    now = datetime.now(tz=UTC)
    r = EntityRead(
        id="01",
        label="x",
        actor_type=ActorType.OTHER,
        description_short=None,
        aliases=[],
        source_refs=[],
        created_via=CreatedVia.MANUAL,
        attributes={},
        tags=[],
        extra={},
        schema_version=1,
        created_at=now,
        updated_at=now,
    )
    assert "embedding" not in r.model_dump()
