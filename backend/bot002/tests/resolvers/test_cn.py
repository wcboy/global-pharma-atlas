from pathlib import Path

import pandas as pd

import bot002.resolvers.base as _base
from bot002.resolvers.country_cn import resolve_batch

FIXTURE = Path(__file__).parent.parent / "fixtures" / "resolver" / "CN_resolved_sample.csv"
ER_OUT_COLS = ["Drug_ID", "Match_Type", "Confidence", "Matched_Name", "Conflict_Flag"]


def _reset_base_caches():
    _base._ROOT_DF = None
    _base._MATCHER = None
    _base._CN_NAME_INDEX = None


def test_cn_resolver_fixture_roundtrip():
    _reset_base_caches()
    df = pd.read_csv(FIXTURE, dtype=str, keep_default_na=False)
    expected = df[ER_OUT_COLS].copy()
    input_df = df.drop(columns=ER_OUT_COLS)

    matcher = _base.get_matcher()
    llm_dict = _base.load_llm_dict()
    cn_dict = _base.load_json(_base.MASTER_DIR / "cn_drug_name_dict.json")

    out = resolve_batch(input_df, matcher, cn_dict, llm_dict)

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

    assert not mismatched, f"CN port diverges on {len(mismatched)} rows: {mismatched[:5]}"
