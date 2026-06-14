"""
resolver_IT — Entity Resolution for Italy (AIFA).

Strategy (per IT_contract.yaml):
  - IT_Active_Ingredient is Latin/English INN → direct matching
  - ATC code available for some rows
  - Low ER complexity

Target: match_rate >= 75%
"""

import logging

import pandas as pd

logger = logging.getLogger(__name__)


def resolve(row: dict, matcher, llm_dict: dict) -> dict:
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_inn

    result = matcher.match_row(row, "IT")
    if result.get("Drug_ID"):
        return result

    it_name = str(row.get("IT_Active_Ingredient") or "").strip()
    llm_inn = (llm_dict.get(it_name) or "").strip()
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
        "IT resolve: %d total, %d matched (%.1f%%)",
        len(df),
        len(matched),
        len(matched) / max(len(df), 1) * 100,
    )
    df = check_conflicts(df, "IT_Active_Ingredient", max_per_id=5)
    return df
