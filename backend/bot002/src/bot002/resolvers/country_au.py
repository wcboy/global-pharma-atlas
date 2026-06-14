"""
resolver_AU — Entity Resolution for Australia (PBS).

AU has AU_ATC_Code + AU_Brand_Name → high match rate expected.
"""

import logging

import pandas as pd

logger = logging.getLogger(__name__)

LEGACY_ATC_ALIASES = {
    # Pembrolizumab/Keytruda moved from the historical monoclonal antibody
    # code to the newer immune checkpoint inhibitor class in the master table.
    "L01XC18": "L01FF02",
}


def resolve(row: dict, matcher, llm_dict: dict) -> dict:
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_inn

    result = matcher.match_row(row, "AU")
    if result.get("Drug_ID"):
        return result

    raw_atc = str(row.get("AU_ATC_Code") or "").strip()
    alias_atc = LEGACY_ATC_ALIASES.get(raw_atc)
    if alias_atc:
        alias_row = dict(row)
        alias_row["AU_ATC_Code"] = alias_atc
        result = matcher.match_row(alias_row, "AU")
        if result.get("Drug_ID"):
            result["Match_Type"] = f"AU_Legacy_ATC_{raw_atc}_to_{alias_atc}"
            return result

    au_name = str(row.get("AU_Brand_Name") or "").strip()
    llm_inn = (llm_dict.get(au_name) or "").strip()
    if llm_inn:
        inn_result = lookup_by_inn(llm_inn, matcher)
        if inn_result:
            inn_result["Match_Type"] = "LLM_Dict_" + inn_result["Match_Type"]
            return inn_result

    return dict(UNMATCHED_RESULT)


def resolve_batch(df: pd.DataFrame, matcher, llm_dict: dict) -> pd.DataFrame:
    from bot002.resolvers.base import check_conflicts

    results = df.apply(lambda row: resolve(row, matcher, llm_dict), axis=1)
    result_df = pd.DataFrame(results.tolist())
    df = pd.concat([df.reset_index(drop=True), result_df], axis=1)

    matched = df[df["Drug_ID"].notna()]
    logger.info(
        "AU resolve: %d total, %d matched (%.1f%%)",
        len(df),
        len(matched),
        len(matched) / max(len(df), 1) * 100,
    )
    df = check_conflicts(df, "AU_Brand_Name", max_per_id=200, revoke=False)
    return df
