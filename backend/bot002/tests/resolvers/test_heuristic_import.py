"""Smoke tests for the ported heuristic matcher in bot002.resolvers.heuristic."""

import pandas as pd


def test_import_surface():
    """All public exports importable + COUNTRY_MAPPINGS has the 10 expected keys."""
    from bot002.resolvers.heuristic import (
        COUNTRY_MAPPINGS,
        HeuristicMatcher,
        normalize_name,
    )

    assert HeuristicMatcher is not None
    assert callable(normalize_name)
    assert isinstance(COUNTRY_MAPPINGS, dict)

    expected = {"AU", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US"}
    assert set(COUNTRY_MAPPINGS.keys()) == expected


def test_normalize_basic():
    """normalize_name lowercases, strips salt suffix 'sodium', collapses whitespace."""
    from bot002.resolvers.heuristic import normalize_name

    # "Amoxicillin Sodium  " -> lower -> "amoxicillin sodium  "
    # -> salt strip removes "sodium" -> "amoxicillin   "
    # -> whitespace collapse -> "amoxicillin"
    assert normalize_name("Amoxicillin Sodium  ") == "amoxicillin"


def test_matcher_loads_root():
    """HeuristicMatcher builds a non-empty English name index from the root CSV.

    Note: the ported constructor takes a DataFrame (root_df), not a CSV path —
    the task brief's `master_csv_path=` kwarg does not exist on HeuristicMatcher.
    We load the CSV here and pass the DataFrame, matching the real signature.
    """
    from bot002.config import BOT002_DATA_ROOT
    from bot002.resolvers.heuristic import HeuristicMatcher

    root_csv = BOT002_DATA_ROOT / "02_dictionaries" / "resolver" / "001_ROOT_EXPANDED.csv"
    assert root_csv.exists(), f"Missing fixture: {root_csv}"

    # Use nrows=500 to keep the smoke test fast.
    root_df = pd.read_csv(root_csv, dtype=str, nrows=500)
    matcher = HeuristicMatcher(root_df)

    # The source-side attribute is `name_index_en` (see heuristic.py ~line 144).
    assert hasattr(matcher, "name_index_en")
    assert len(matcher.name_index_en) > 0
