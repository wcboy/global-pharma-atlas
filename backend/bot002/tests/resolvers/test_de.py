from pathlib import Path

import pandas as pd

import bot002.resolvers.base as _base
import bot002.resolvers.country_de as country_de
from bot002.resolvers.country_de import resolve, resolve_batch

FIXTURE = Path(__file__).parent.parent / "fixtures" / "resolver" / "DE_resolved_sample.csv"
ER_OUT_COLS = ["Drug_ID", "Match_Type", "Confidence", "Matched_Name", "Conflict_Flag"]


def _reset_base_caches():
    _base._ROOT_DF = None
    _base._MATCHER = None
    _base._CN_NAME_INDEX = None


def test_de_resolver_fixture_roundtrip():
    _reset_base_caches()
    df = pd.read_csv(FIXTURE, dtype=str, keep_default_na=False)
    expected = df[ER_OUT_COLS].copy()
    input_df = df.drop(columns=ER_OUT_COLS)

    matcher = _base.get_matcher()
    llm_dict = _base.load_llm_dict()
    group_dict = _base.load_json(_base.STAGING_DIR / "de_group_llm_resolved.json")

    out = resolve_batch(input_df, matcher, group_dict, llm_dict)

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

    assert not mismatched, f"DE port diverges on {len(mismatched)} rows: {mismatched[:5]}"


def test_de_group_fallback_blocks_non_injectable_filgrastim_group_rows():
    _reset_base_caches()
    matcher = _base.get_matcher()
    group_dict = _base.load_json(_base.STAGING_DIR / "de_group_llm_resolved.json")

    out = resolve(
        {
            "DE_generic_name_en": "ARTELAC EDO 3.2MG/ML ATR",
            "DE_fixed_amount_group": "Filgrastim, Gruppe 1",
            "DE_dosage_form": "AUGT",
        },
        matcher,
        group_dict,
        {},
    )

    assert out["Drug_ID"] is None
    assert out["Match_Type"] == "DE_Group_Blocked"
    assert out["Resolver_Block_Reason"] in {"DE_GROUP_NAME_MISMATCH", "DE_GROUP_DOSAGE_MISMATCH"}


def test_de_resolve_batch_resolves_duplicate_keys_once(monkeypatch):
    calls = []

    def fake_resolve(row, matcher, group_dict, llm_dict):
        calls.append(row["DE_generic_name_en"])
        return {
            "Drug_ID": f"Drug_{row['DE_generic_name_en']}",
            "Match_Type": "FAKE",
            "Confidence": 1.0,
            "Matched_Name": row["DE_generic_name_en"],
        }

    monkeypatch.setattr(country_de, "resolve", fake_resolve)
    df = pd.DataFrame(
        [
            {
                "DE_generic_name_en": "A",
                "DE_fixed_amount_group": "Group 1",
                "DE_dosage_form": "TAB",
            },
            {
                "DE_generic_name_en": "A",
                "DE_fixed_amount_group": "Group 1",
                "DE_dosage_form": "TAB",
            },
            {
                "DE_generic_name_en": "B",
                "DE_fixed_amount_group": "Group 1",
                "DE_dosage_form": "TAB",
            },
        ]
    )

    out = country_de.resolve_batch(df, object(), {}, {})

    assert calls == ["A", "B"]
    assert out["Drug_ID"].tolist() == ["Drug_A", "Drug_A", "Drug_B"]
