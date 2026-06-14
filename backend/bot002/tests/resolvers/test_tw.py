from pathlib import Path

import pandas as pd

import bot002.resolvers.base as _base
from bot002.resolvers.country_tw import resolve_batch
from bot002.resolvers.heuristic import HeuristicMatcher

FIXTURE = Path(__file__).parent.parent / "fixtures" / "resolver" / "TW_resolved_sample.csv"
ER_OUT_COLS = ["Drug_ID", "Match_Type", "Confidence", "Matched_Name", "Conflict_Flag"]


def _reset_base_caches():
    _base._ROOT_DF = None
    _base._MATCHER = None
    _base._CN_NAME_INDEX = None


def test_tw_resolver_fixture_roundtrip():
    _reset_base_caches()
    df = pd.read_csv(FIXTURE, dtype=str, keep_default_na=False)
    expected = df[ER_OUT_COLS].copy()
    input_df = df.drop(columns=ER_OUT_COLS)

    matcher = _base.get_matcher()
    llm_dict = _base.load_llm_dict()

    out = resolve_batch(input_df, matcher, llm_dict)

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

    assert not mismatched, f"TW port diverges on {len(mismatched)} rows: {mismatched[:5]}"


def test_tw_resolver_overrides_conflicting_atc_with_direct_ingredient_evidence():
    root = pd.DataFrame(
        [
            {
                "Drug_ID": "Drug_RIBO",
                "generic_name_en": "riboflavin",
                "generic_name_cn": "",
                "brand_name_jp": "",
                "atc_code": "A11HA04",
            },
            {
                "Drug_ID": "Drug_KCL",
                "generic_name_en": "potassium chloride",
                "generic_name_cn": "",
                "brand_name_jp": "",
                "atc_code": "A12BA01",
            },
        ]
    )
    df = pd.DataFrame(
        [
            {
                "TW_Ingredient": "RIBOFLAVIN PHOSPHATE SODIUM .3 MG",
                "TW_ATC_Code": "A12BA01",
            }
        ]
    )

    out = resolve_batch(df, HeuristicMatcher(root), {})

    assert out.loc[0, "Drug_ID"] == "Drug_RIBO"
    assert out.loc[0, "Match_Type"].startswith("TW_INN_Override")
    assert out.loc[0, "Resolver_Block_Reason"] == "TW_ATC_NAME_CONFLICT"
    assert "blocked_candidate=Drug_KCL" in out.loc[0, "Resolver_Evidence"]


def test_tw_resolver_does_not_override_route_specific_same_ingredient_atc():
    root = pd.DataFrame(
        [
            {
                "Drug_ID": "Drug_DERM",
                "generic_name_en": "aciclovir",
                "generic_name_cn": "",
                "brand_name_jp": "",
                "atc_code": "D06BB03",
            },
            {
                "Drug_ID": "Drug_EYE",
                "generic_name_en": "aciclovir",
                "generic_name_cn": "",
                "brand_name_jp": "",
                "atc_code": "S01AD03",
            },
        ]
    )
    df = pd.DataFrame(
        [
            {
                "TW_Ingredient": "ACICLOVIR 50 MG/GM",
                "TW_ATC_Code": "D06BB03",
            }
        ]
    )

    out = resolve_batch(df, HeuristicMatcher(root), {})

    assert out.loc[0, "Drug_ID"] == "Drug_DERM"
    assert out.loc[0, "Resolver_Block_Reason"] == ""
    assert "primary_match_same_ingredient_guard" in out.loc[0, "Resolver_Evidence"]
