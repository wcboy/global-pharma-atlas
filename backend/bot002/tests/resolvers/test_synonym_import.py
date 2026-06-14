"""Import + behaviour smoke tests for bot002.resolvers.synonym."""

from bot002.resolvers.synonym import (
    INN_PASSTHROUGH,
    USAN_TO_INN,
    get_all_aliases,
    resolve_usan,
)


def test_import_surface():
    assert isinstance(USAN_TO_INN, dict)
    assert isinstance(INN_PASSTHROUGH, set)
    assert callable(resolve_usan)
    assert callable(get_all_aliases)


def test_resolve_known_usan():
    assert resolve_usan("acetaminophen") == "paracetamol"
    # Source applies .strip().lower() (line 109), so mixed case resolves.
    assert resolve_usan("Epinephrine") == "adrenaline"


def test_resolve_unknown_passthrough():
    assert resolve_usan("ZZZ-not-a-drug") == "ZZZ-not-a-drug"
    assert resolve_usan("") == ""
    assert resolve_usan(None) is None


def test_get_all_aliases():
    aliases = get_all_aliases("paracetamol")
    assert "acetaminophen" in aliases
    # Self-reference excluded per source logic (k != target).
    assert "paracetamol" not in aliases
