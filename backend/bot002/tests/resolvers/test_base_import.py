"""Smoke tests for the ported base resolver in bot002.resolvers.base."""

from __future__ import annotations

import pandas as pd
import pytest


@pytest.fixture(autouse=True)
def _reset_base_globals():
    """Reset module-level caches so tests don't leak state across each other."""
    import bot002.resolvers.base as base

    base._ROOT_DF = None
    base._CN_NAME_INDEX = None
    base._MATCHER = None
    yield
    base._ROOT_DF = None
    base._CN_NAME_INDEX = None
    base._MATCHER = None


def test_import_surface():
    """All public exports must be importable from bot002.resolvers.base."""
    from bot002.resolvers.base import (
        MASTER_DIR,
        STAGING_DIR,
        UNMATCHED_RESULT,
        build_cn_name_index,
        check_conflicts,
        get_matcher,
        get_root_df,
        load_json,
        load_llm_dict,
        lookup_by_cn,
        lookup_by_inn,
    )

    assert callable(get_root_df)
    assert callable(get_matcher)
    assert callable(load_json)
    assert callable(load_llm_dict)
    assert callable(build_cn_name_index)
    assert callable(lookup_by_cn)
    assert callable(lookup_by_inn)
    assert callable(check_conflicts)
    assert isinstance(UNMATCHED_RESULT, dict)
    assert MASTER_DIR is not None
    assert STAGING_DIR is not None


def test_paths_resolve_correctly():
    """MASTER_DIR and STAGING_DIR point at the new bot002 data layout."""
    from bot002.resolvers.base import MASTER_DIR, STAGING_DIR

    assert MASTER_DIR.name == "resolver"
    assert MASTER_DIR.parent.name == "02_dictionaries"
    assert STAGING_DIR.name == "resolved"
    assert STAGING_DIR.parent.name == "03_staging"


def test_load_root_and_cn_index():
    """get_root_df + build_cn_name_index return non-trivial data from the new layout."""
    from bot002.resolvers.base import build_cn_name_index, get_root_df

    df = get_root_df()
    assert isinstance(df, pd.DataFrame)
    assert len(df) >= 5000
    assert "Drug_ID" in df.columns
    assert "generic_name_cn" in df.columns

    cn_index = build_cn_name_index()
    assert isinstance(cn_index, dict)
    assert len(cn_index) >= 100
    for v in cn_index.values():
        assert isinstance(v, str)
        assert len(v) > 0


def test_get_root_df_filters_broad_placeholder_names(tmp_path, monkeypatch):
    import bot002.resolvers.base as base

    resolver_dir = tmp_path / "resolver"
    resolver_dir.mkdir()
    pd.DataFrame(
        [
            {"Drug_ID": "Drug_bad", "generic_name_en": "combinations", "generic_name_cn": ""},
            {
                "Drug_ID": "Drug_keep_combo",
                "generic_name_en": "sodium fluoride, combinations",
                "generic_name_cn": "",
            },
            {
                "Drug_ID": "Drug_keep",
                "generic_name_en": "methotrexate",
                "generic_name_cn": "甲氨蝶呤",
            },
        ]
    ).to_csv(resolver_dir / "001_ROOT_EXPANDED.csv", index=False)
    monkeypatch.setattr(base, "MASTER_DIR", resolver_dir)

    df = base.get_root_df()

    assert df["Drug_ID"].tolist() == ["Drug_keep_combo", "Drug_keep"]


def test_check_conflicts_revokes():
    """Drug_IDs with >max_per_id distinct names get revoked; others untouched."""
    from bot002.resolvers.base import check_conflicts

    rows = [
        # Drug_ID=X appears with 6 distinct names → should be revoked
        {
            "Drug_ID": "X",
            "name": "n1",
            "Match_Type": "ROOT_EN",
            "Confidence": 0.9,
            "Matched_Name": "n1",
        },
        {
            "Drug_ID": "X",
            "name": "n2",
            "Match_Type": "ROOT_EN",
            "Confidence": 0.9,
            "Matched_Name": "n2",
        },
        {
            "Drug_ID": "X",
            "name": "n3",
            "Match_Type": "ROOT_EN",
            "Confidence": 0.9,
            "Matched_Name": "n3",
        },
        {
            "Drug_ID": "X",
            "name": "n4",
            "Match_Type": "ROOT_EN",
            "Confidence": 0.9,
            "Matched_Name": "n4",
        },
        {
            "Drug_ID": "X",
            "name": "n5",
            "Match_Type": "ROOT_EN",
            "Confidence": 0.9,
            "Matched_Name": "n5",
        },
        {
            "Drug_ID": "X",
            "name": "n6",
            "Match_Type": "ROOT_EN",
            "Confidence": 0.9,
            "Matched_Name": "n6",
        },
        # Drug_ID=Y appears with 2 distinct names → should stay
        {
            "Drug_ID": "Y",
            "name": "y1",
            "Match_Type": "ROOT_EN",
            "Confidence": 0.9,
            "Matched_Name": "y1",
        },
        {
            "Drug_ID": "Y",
            "name": "y2",
            "Match_Type": "ROOT_EN",
            "Confidence": 0.9,
            "Matched_Name": "y2",
        },
    ]
    df = pd.DataFrame(rows)
    result = check_conflicts(df, name_col="name", max_per_id=5, revoke=True)

    x_rows = result[result["name"].str.startswith("n")]
    y_rows = result[result["name"].str.startswith("y")]

    # All X rows: flagged, revoked (Drug_ID→NaN, Match_Type→CONFLICT_Revoked)
    assert x_rows["Conflict_Flag"].all()
    assert (x_rows["Match_Type"] == "CONFLICT_Revoked").all()
    assert x_rows["Drug_ID"].isna().all()

    # Y rows: untouched
    assert not y_rows["Conflict_Flag"].any()
    assert (y_rows["Drug_ID"] == "Y").all()
