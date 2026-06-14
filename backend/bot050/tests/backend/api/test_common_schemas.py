"""Tests for shared API schema primitives."""

from __future__ import annotations

from bot050.api.schemas.common import IDParam, ListResponse


def test_id_param_strips_whitespace() -> None:
    p = IDParam(id="  abc  ")
    assert p.id == "abc"


def test_id_param_rejects_empty_after_strip() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        IDParam(id="    ")


def test_list_response_default_total_matches_items() -> None:
    r = ListResponse[int](items=[1, 2, 3])
    assert r.items == [1, 2, 3]
    assert r.total == 3


def test_list_response_explicit_total_overrides() -> None:
    r = ListResponse[int](items=[1, 2, 3], total=42)
    assert r.total == 42
