"""Test ULID generation: format, monotonicity, uniqueness."""

from __future__ import annotations

import re

from bot050.persistence.ids import new_id

ULID_PATTERN = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")


def test_new_id_returns_26_char_crockford_base32() -> None:
    value = new_id()
    assert isinstance(value, str)
    assert len(value) == 26
    assert ULID_PATTERN.match(value), f"{value!r} is not Crockford base32"


def test_new_id_returns_unique_values_in_a_batch() -> None:
    ids = {new_id() for _ in range(1000)}
    assert len(ids) == 1000


def test_new_ids_are_lexicographically_sortable_by_creation_order() -> None:
    ids = [new_id() for _ in range(50)]
    assert ids == sorted(ids), "ULIDs must be monotonic when generated in sequence"
