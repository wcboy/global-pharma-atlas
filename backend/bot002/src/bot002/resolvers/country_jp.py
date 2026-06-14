"""
resolver_JP — Entity Resolution for Japan (厚生労働省 薬価基準).

Strategy (per JP_contract.yaml):
  - JP_IngredientName is Japanese → needs jp_translation_dict.json
  - NFKC normalization for full-width characters
  - Salt-form stripping for hydrate/salt variants
  - Critical fix: empty JP_OriginalGenericClass = Generic (not Unknown)

Target: match_rate >= 70%
"""

import logging
import re
import unicodedata

import pandas as pd

logger = logging.getLogger(__name__)

# Salt/hydrate suffixes commonly appended to Japanese translated drug names
_SALT_RE = re.compile(
    r"\s+(?:"
    r"hydro(?:chloride|bromide)\s+(?:mono|di|tri|hemi)?hydrate"
    r"|(?:di)?hydro(?:chloride|bromide)"
    r"|(?:mono|di|tri|hemi)?hydrate"
    r"|mesilate|mesylate|maleate|fumarate|tartrate|succinate|besylate|tosylate"
    r"|sodium|potassium|calcium|magnesium"
    r"|acetate|phosphate|sulfate|nitrate|citrate|lactate|gluconate"
    r"|propionate|butyrate|valerate|furoate"
    r")",
    re.IGNORECASE,
)


def nfkc_normalize(text: str) -> str:
    """Normalize full-width chars to ASCII (e.g., Ａ→A, １→1)."""
    if not text:
        return text
    return unicodedata.normalize("NFKC", text)


def _strip_salt(name: str) -> str:
    """Remove salt/hydrate suffixes: 'paroxetine hydrochloride hemihydrate' → 'paroxetine'."""
    return _SALT_RE.sub("", name).strip()


def resolve(row: dict, matcher, jp_dict: dict, llm_dict: dict, gemini_atc: dict = None) -> dict:
    """
    Resolve a single JP row to a Drug_ID.

    Args:
        jp_dict: jp_translation_dict.json {jp_name: english_inn}
        llm_dict: global_unmapped_llm_dict.json
        gemini_atc: jp_gemini_atc_dict.json {en_name_lower: {inn_en, atc_code}}
    """
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_inn

    jp_name = nfkc_normalize(str(row.get("JP_IngredientName") or "").strip())

    # Step 1: jp_translation_dict lookup
    eng_inn = (jp_dict.get(jp_name) or "").strip()
    if eng_inn:
        inn_result = lookup_by_inn(eng_inn, matcher)
        if inn_result:
            inn_result["Match_Type"] = "JP_TransDict_" + inn_result["Match_Type"]
            return inn_result

        # Step 1b: salt-stripping fallback
        stripped = _strip_salt(eng_inn)
        if stripped and stripped != eng_inn:
            inn_result = lookup_by_inn(stripped, matcher)
            if inn_result:
                inn_result["Match_Type"] = "JP_SaltStrip_" + inn_result["Match_Type"]
                return inn_result

        # Step 1c: Gemini ATC lookup (for drugs not in ROOT)
        if gemini_atc:
            gem = gemini_atc.get(eng_inn.lower()) or gemini_atc.get(
                stripped.lower() if stripped else ""
            )
            if gem and gem.get("atc_code"):
                atc_code = gem["atc_code"].split(",")[0].strip()  # take first if multi
                if atc_code in matcher.atc_index:
                    candidates = matcher.atc_index[atc_code]
                    if len(candidates) == 1:
                        cand = candidates[0]
                        return {
                            "Drug_ID": cand["Drug_ID"],
                            "Match_Type": "JP_GeminiATC_Exact",
                            "Confidence": 0.85,
                            "Matched_Name": cand["generic_name_en"],
                        }
                # Try ATC prefix (first 5 chars) if exact fails
                if atc_code and len(atc_code) >= 5:
                    prefix = atc_code[:5]
                    candidates = matcher.atc_index.get(prefix, [])
                    if len(candidates) == 1:
                        cand = candidates[0]
                        return {
                            "Drug_ID": cand["Drug_ID"],
                            "Match_Type": "JP_GeminiATC_Prefix",
                            "Confidence": 0.75,
                            "Matched_Name": cand["generic_name_en"],
                        }
                # Also try lookup_by_inn on the Gemini-standardized INN
                gem_inn = gem.get("inn_en", "")
                if gem_inn and gem_inn.lower() != eng_inn.lower():
                    inn_result = lookup_by_inn(gem_inn, matcher)
                    if inn_result:
                        inn_result["Match_Type"] = "JP_GeminiINN_" + inn_result["Match_Type"]
                        return inn_result

    # Step 2: heuristic_matcher (has JP brand name index)
    result = matcher.match_row(row, "JP")
    if result.get("Drug_ID"):
        return result

    # Step 3: LLM dict fallback
    llm_inn = (llm_dict.get(jp_name) or "").strip()
    if llm_inn:
        inn_result = lookup_by_inn(llm_inn, matcher)
        if inn_result:
            inn_result["Match_Type"] = "LLM_Dict_" + inn_result["Match_Type"]
            return inn_result

    return dict(UNMATCHED_RESULT)


def resolve_batch(df: pd.DataFrame, matcher, jp_dict: dict, llm_dict: dict) -> pd.DataFrame:
    from bot002.resolvers.base import STAGING_DIR, check_conflicts, load_json

    # Auto-load Gemini ATC dict if available
    gemini_atc_path = STAGING_DIR / "jp_gemini_atc_dict.json"
    gemini_atc = {}
    if gemini_atc_path.exists():
        gemini_atc = load_json(gemini_atc_path)
        logger.info(f"Loaded Gemini ATC dict: {len(gemini_atc)} entries")

    results = df.apply(lambda row: resolve(row, matcher, jp_dict, llm_dict, gemini_atc), axis=1)
    result_df = pd.DataFrame(results.tolist())
    df = pd.concat([df.reset_index(drop=True), result_df], axis=1)

    matched = df[df["Drug_ID"].notna()]
    logger.info(
        "JP resolve: %d total, %d matched (%.1f%%)",
        len(df),
        len(matched),
        len(matched) / max(len(df), 1) * 100,
    )
    df = check_conflicts(df, "JP_IngredientName", max_per_id=200, revoke=False)
    return df
