"""
resolver_FR — Entity Resolution for France (CEPS/CNAM).

FR has FR_ATC5_Code + FR_Drug_Name → ATC-based matching primary.
"""

import logging

import pandas as pd

logger = logging.getLogger(__name__)


def resolve(row: dict, matcher, llm_dict: dict) -> dict:
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_inn

    result = matcher.match_row(row, "FR")
    if result.get("Drug_ID"):
        return result

    fr_name = str(row.get("FR_Drug_Name") or "").strip()
    llm_inn = (llm_dict.get(fr_name) or "").strip()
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
        "FR resolve: %d total, %d matched (%.1f%%)",
        len(df),
        len(matched),
        len(matched) / max(len(df), 1) * 100,
    )
    df = check_conflicts(df, "FR_Drug_Name", max_per_id=200, revoke=False)
    return df
