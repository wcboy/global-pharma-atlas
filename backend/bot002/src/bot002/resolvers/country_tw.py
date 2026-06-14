"""
resolver_TW — Entity Resolution for Taiwan (NHI).

TW has TW_ATC_Code + TW_Ingredient → ATC + English INN matching.
"""

import logging
import re

import pandas as pd

logger = logging.getLogger(__name__)

_COMBINATION_MARKERS = re.compile(r"[+]|(?:\band\b)|(?:\bwith\b)", re.IGNORECASE)


def _with_resolver_audit(
    result: dict,
    *,
    evidence: str = "",
    block_reason: str = "",
) -> dict:
    audited = dict(result)
    audited["Resolver_Evidence"] = evidence
    audited["Resolver_Block_Reason"] = block_reason
    return audited


def _tw_direct_ingredient_match(row: dict, matcher) -> dict | None:
    from bot002.resolvers.base import lookup_by_inn

    ingredient = str(row.get("TW_Ingredient") or "").strip()
    if not ingredient:
        return None
    candidates = [ingredient]
    stripped_dose = re.sub(
        r"\s+(?:\d+(?:\.\d+)?|\.\d+)\s*" r"(?:mg|g|mcg|ug|µg|μg|ng|iu|i\.u\.|u|unit|units)\b.*$",
        "",
        ingredient,
        flags=re.IGNORECASE,
    ).strip()
    if stripped_dose and stripped_dose != ingredient:
        candidates.append(stripped_dose)
    if "+" in ingredient:
        first = ingredient.split("+", 1)[0].strip()
        if first:
            candidates.append(first)

    for candidate in candidates:
        result = lookup_by_inn(candidate, matcher)
        if result:
            return result
    return None


def _audit_text(value: object) -> str:
    text = str(value or "").strip()
    return "" if text.lower() in {"nan", "none"} else text


def _normalized_tokens(text: object) -> set[str]:
    from bot002.resolvers.heuristic import normalize_name

    normalized = normalize_name(_audit_text(text), "en")
    normalized = re.sub(
        r"\b\d+(?:\.\d+)?\s*(?:mg|g|mcg|ug|ng|ml|iu|u|unit|units|gm)\b",
        " ",
        normalized,
        flags=re.IGNORECASE,
    )
    return {token for token in normalized.split() if len(token) >= 3}


def _same_or_source_contains_candidate(
    source: object, candidate_name: object, direct_name: object
) -> bool:
    candidate_tokens = _normalized_tokens(candidate_name)
    direct_tokens = _normalized_tokens(direct_name)
    source_tokens = _normalized_tokens(source)
    if candidate_tokens and direct_tokens and candidate_tokens == direct_tokens:
        return True
    return bool(candidate_tokens and candidate_tokens <= source_tokens)


def _basic_evidence(row: dict, result: dict, *, rule: str) -> str:
    return (
        f"country=TW;rule={rule};"
        f"source_ingredient={_audit_text(row.get('TW_Ingredient'))};"
        f"source_atc={_audit_text(row.get('TW_ATC_Code'))};"
        f"drug_id={_audit_text(result.get('Drug_ID'))};"
        f"match_type={_audit_text(result.get('Match_Type'))};"
        f"confidence={_audit_text(result.get('Confidence'))};"
        f"matched_name={_audit_text(result.get('Matched_Name'))}"
    )


def _resolve_with_direct_ingredient_veto(row: dict, matcher, candidate: dict) -> dict:
    direct = _tw_direct_ingredient_match(row, matcher)
    if not direct or not direct.get("Drug_ID"):
        return _with_resolver_audit(
            candidate,
            evidence=_basic_evidence(row, candidate, rule="primary_match"),
        )

    source = str(row.get("TW_Ingredient") or "").strip()
    candidate_id = candidate.get("Drug_ID")
    direct_id = direct.get("Drug_ID")
    if candidate_id and candidate_id != direct_id:
        if _COMBINATION_MARKERS.search(source):
            return _with_resolver_audit(
                candidate,
                evidence=(
                    f"{_basic_evidence(row, candidate, rule='primary_match_combo_guard')};"
                    f"direct_candidate={direct_id};"
                    f"direct_match_type={direct.get('Match_Type')}"
                ),
            )
        if _same_or_source_contains_candidate(
            source,
            candidate.get("Matched_Name"),
            direct.get("Matched_Name"),
        ):
            return _with_resolver_audit(
                candidate,
                evidence=(
                    f"{_basic_evidence(row, candidate, rule='primary_match_same_ingredient_guard')};"
                    f"direct_candidate={direct_id};"
                    f"direct_match_type={direct.get('Match_Type')}"
                ),
            )
        direct["Match_Type"] = f"TW_INN_Override_{direct.get('Match_Type')}"
        direct["Confidence"] = min(float(direct.get("Confidence") or 0.0), 0.97)
        return _with_resolver_audit(
            direct,
            evidence=(
                f"country=TW;rule=direct_ingredient_veto;"
                f"source_ingredient={source};"
                f"blocked_candidate={candidate_id};"
                f"blocked_match_type={candidate.get('Match_Type')};"
                f"accepted_candidate={direct_id};"
                f"accepted_match_type={direct.get('Match_Type')}"
            ),
            block_reason="TW_ATC_NAME_CONFLICT",
        )

    if not candidate_id:
        direct["Match_Type"] = f"TW_INN_{direct.get('Match_Type')}"
        return _with_resolver_audit(
            direct,
            evidence=(
                f"country=TW;rule=direct_ingredient_match;"
                f"source_ingredient={source};accepted_candidate={direct_id}"
            ),
        )

    return _with_resolver_audit(
        candidate,
        evidence=_basic_evidence(row, candidate, rule="primary_match"),
    )


def resolve(row: dict, matcher, llm_dict: dict) -> dict:
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_inn

    result = matcher.match_row(row, "TW")
    if result.get("Drug_ID"):
        return _resolve_with_direct_ingredient_veto(row, matcher, result)

    tw_name = str(row.get("TW_Ingredient") or "").strip()
    direct = _tw_direct_ingredient_match(row, matcher)
    if direct and direct.get("Drug_ID"):
        direct["Match_Type"] = f"TW_INN_{direct.get('Match_Type')}"
        return _with_resolver_audit(
            direct,
            evidence=(
                f"country=TW;rule=direct_ingredient_match;"
                f"source_ingredient={tw_name};accepted_candidate={direct.get('Drug_ID')}"
            ),
        )

    llm_inn = (llm_dict.get(tw_name) or "").strip()
    if llm_inn:
        inn_result = lookup_by_inn(llm_inn, matcher)
        if inn_result:
            inn_result["Match_Type"] = "LLM_Dict_" + inn_result["Match_Type"]
            return _with_resolver_audit(
                inn_result,
                evidence=(
                    f"country=TW;rule=llm_dict;"
                    f"source_ingredient={tw_name};llm_inn={llm_inn};"
                    f"accepted_candidate={inn_result.get('Drug_ID')}"
                ),
            )

    return _with_resolver_audit(
        dict(UNMATCHED_RESULT),
        evidence=f"country=TW;rule=unmatched;source_ingredient={tw_name}",
    )


def resolve_batch(df: pd.DataFrame, matcher, llm_dict: dict) -> pd.DataFrame:
    from bot002.resolvers.base import check_conflicts

    key_cols = [col for col in ("TW_Ingredient", "TW_ATC_Code") if col in df.columns]
    if key_cols:
        unique_keys = df[key_cols].drop_duplicates().reset_index(drop=True)
        results = unique_keys.apply(lambda row: resolve(row, matcher, llm_dict), axis=1)
        result_df = pd.concat(
            [unique_keys, pd.DataFrame(results.tolist())],
            axis=1,
        )
        df = df.merge(result_df, on=key_cols, how="left")
    else:
        results = df.apply(lambda row: resolve(row, matcher, llm_dict), axis=1)
        result_df = pd.DataFrame(results.tolist())
        df = pd.concat([df.reset_index(drop=True), result_df], axis=1)

    matched = df[df["Drug_ID"].notna()]
    logger.info(
        "TW resolve: %d total, %d matched (%.1f%%)",
        len(df),
        len(matched),
        len(matched) / max(len(df), 1) * 100,
    )
    df = check_conflicts(df, "TW_Ingredient", max_per_id=200, revoke=False)
    return df
