from pathlib import Path

import pandas as pd

import bot002.resolvers.base as _base
from bot002.resolvers.country_au import resolve_batch

FIXTURE = Path(__file__).parent.parent / "fixtures" / "resolver" / "AU_resolved_sample.csv"
ER_OUT_COLS = ["Drug_ID", "Match_Type", "Confidence", "Matched_Name", "Conflict_Flag"]


def _reset_base_caches():
    _base._ROOT_DF = None
    _base._MATCHER = None
    _base._CN_NAME_INDEX = None


def test_au_resolver_fixture_roundtrip():
    """Port reproduces legacy Drug_ID + Match_Type on 30-row fixture (non-revoked rows)."""
    _reset_base_caches()
    df = pd.read_csv(FIXTURE, dtype=str, keep_default_na=False)
    expected = df[ER_OUT_COLS].copy()
    input_df = df.drop(columns=ER_OUT_COLS)

    matcher = _base.get_matcher()
    llm_dict = _base.load_llm_dict()

    out = resolve_batch(input_df, matcher, llm_dict)

    # Compare on rows where legacy did NOT revoke via CONFLICT (Conflict_Flag=False)
    mask = expected["Conflict_Flag"].astype(str).str.lower() != "true"
    mismatched = []
    for i in out.index[mask]:
        got_id = str(out.at[i, "Drug_ID"]) if pd.notna(out.at[i, "Drug_ID"]) else ""
        exp_id = (
            str(expected.at[i, "Drug_ID"]) if expected.at[i, "Drug_ID"] not in ("", "nan") else ""
        )
        got_mt = str(out.at[i, "Match_Type"]) if pd.notna(out.at[i, "Match_Type"]) else ""
        exp_mt = (
            str(expected.at[i, "Match_Type"])
            if expected.at[i, "Match_Type"] not in ("", "nan")
            else ""
        )
        if (got_id, got_mt) != (exp_id, exp_mt):
            mismatched.append((i, (exp_id, exp_mt), (got_id, got_mt)))

    assert not mismatched, (
        f"AU port diverges from legacy on {len(mismatched)} rows: {mismatched[:5]}"
    )


def test_au_resolver_maps_legacy_keytruda_atc():
    """PBS historical Keytruda rows use legacy ATC L01XC18, not current L01FF02."""
    _reset_base_caches()
    df = pd.DataFrame(
        [
            {
                "AU_Brand_Name": "Keytruda 50 mg injection: powder for, 50 mg vial",
                "AU_ATC_Code": "L01XC18",
            },
            {
                "AU_Brand_Name": "Keytruda 100 mg/4 mL concentrated injection, 4 mL vial",
                "AU_ATC_Code": "L01XC18",
            },
        ]
    )

    out = resolve_batch(df, _base.get_matcher(), _base.load_llm_dict())

    assert out["Drug_ID"].tolist() == ["Drug_0001", "Drug_0001"]
    assert out["Match_Type"].tolist() == [
        "AU_Legacy_ATC_L01XC18_to_L01FF02",
        "AU_Legacy_ATC_L01XC18_to_L01FF02",
    ]
