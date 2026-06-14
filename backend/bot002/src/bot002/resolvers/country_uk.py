"""
resolver_UK — Entity Resolution for UK (NHS Drug Tariff).

UK generic_name_uk = full product description:
  "Carbamazepine 200mg tablets 84 tablet"
Need to strip strength + dosage form + pack size → "Carbamazepine"
"""

import logging
import re

import pandas as pd

logger = logging.getLogger(__name__)

# UK dosage form words to strip
_UK_DOSAGE_FORMS = re.compile(
    r"\b(tablets?|capsules?|injection|solution|cream|ointment|gel|drops?"
    r"|suppositories|pessaries|sachets?|patches?|inhalers?|spray"
    r"|suspension|liquid|syrup|powder|granules?|lozenges?|pastilles?"
    r"|enema|pessary|vials?|ampoules?|cartridges?|pre-filled"
    r"|modified-release|gastro-resistant|effervescent|chewable"
    r"|soluble|dispersible|lyophilisates?|medicated|dry|scalp"
    r"|concentrated|actuated|breath|prolonged-release|lacquer"
    r"|disposable|mouthwash|wash|foam|emollient|collodion|shampoo|lotion"
    r"|oral|topical|nasal|ophthalmic|rectal|vaginal"
    r"|grams?|litres?|meters?|strips?|applicators?|blisters?)\b",
    re.IGNORECASE,
)

# Strength pattern (200mg, 500mg/5ml, 250nanogram, 3.1-3.7g/5ml, etc.)
# Note: % handled separately since it is not a word character
_UK_STRENGTH = re.compile(
    r"\b\d+[,.]?\d*(?:-\d+[,.]?\d*)?\s*"
    r"(?:mg|ml|g|mcg|microgram|micrograms|nanograms?|nanogram"
    r"|units?|iu|mmol)"
    r"(?:[/]\d*\s*(?:mg|ml|g|mcg|dose|actuation|hour))?\b",
    re.IGNORECASE,
)
# Percentage concentrations: "1%", "0.3%", "10%", "2.5%"
_UK_PERCENT = re.compile(r"\b\d+[,.]?\d*\s*%")

# Pack size: trailing "N unit" pattern
_UK_PACK = re.compile(
    r"\b\d+\s*(tablets?|capsules?|sachets?|patches?|dose|ml|gram"
    r"|vials?|ampoules?|applicators?|suppository|pessary|unit dose"
    r"|pre-filled disposable injection)\s*$",
    re.IGNORECASE,
)


_UK_TRAILING_NUMBER = re.compile(r"\s+\d+\.?\d*\s*$")

# Trailing noise phrases to strip after main cleaning
_UK_NOISE_PHRASES = re.compile(
    r"\b(sugar free|preservative free|CFC free|unit dose|disposable|devices?"
    r"|for infusion|for injection|and solvent|with device|medicated)"
    r"(\s+(for|and|with))?\b",
    re.IGNORECASE,
)

# Route of administration
_UK_ROUTES = re.compile(
    r"\b(oral|topical|nasal|ophthalmic|rectal|vaginal|sublingual|buccal"
    r"|ear|eye|nose|inhalation)\b",
    re.IGNORECASE,
)


def preprocess_uk_name(name: str) -> str:
    """Strip strength, dosage form, and pack info from UK product description."""
    result = _UK_PACK.sub("", name)  # "84 tablet" first (before stripping "tablet")
    result = _UK_PERCENT.sub("", result)  # "1%" before strength (% is non-word char)
    result = _UK_STRENGTH.sub("", result)
    result = _UK_DOSAGE_FORMS.sub("", result)
    result = _UK_NOISE_PHRASES.sub("", result)
    result = _UK_ROUTES.sub("", result)
    result = _UK_TRAILING_NUMBER.sub("", result)  # catch leftover pack numbers
    # Final cleanup: catch any residual "250nanogram" or isolated numbers
    result = re.sub(
        r"\b\d+[,.]?\d*(?:-\d+[,.]?\d*)?\s*(?:nanograms?|micrograms?)\b",
        "",
        result,
        flags=re.IGNORECASE,
    )
    # Strip orphan numbers and stray % left after all cleaning
    result = re.sub(r"\b\d+[,.]?\d*\b", "", result)
    result = result.replace("%", "")
    # Clean up leftover prepositions / noise words
    result = re.sub(r"\b(for|and|with|in|of)\s*$", "", result.strip())
    result = re.sub(r"\s+", " ", result).strip()
    # Strip trailing punctuation artifacts
    result = re.sub(r"[/'\-]+$", "", result).strip()
    return result


def _extract_first_ingredient(cleaned: str) -> str:
    """For combo drugs like 'Paracetamol / Ibuprofen', extract first ingredient."""
    if "/" in cleaned:
        first = cleaned.split("/")[0].strip()
        if first:
            return first
    return cleaned


def resolve(row: dict, matcher, llm_dict: dict) -> dict:
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_inn

    # Step 1: Try raw name first
    result = matcher.match_row(row, "UK")
    if result.get("Drug_ID"):
        return result

    # Step 2: Preprocess UK name (strip strength/form/pack)
    uk_name = str(row.get("generic_name_uk") or "").strip()
    cleaned = preprocess_uk_name(uk_name)
    if cleaned and cleaned != uk_name:
        clean_row = dict(row)
        clean_row["generic_name_uk"] = cleaned
        result = matcher.match_row(clean_row, "UK")
        if result.get("Drug_ID"):
            result["Match_Type"] = "UK_Clean_" + result["Match_Type"]
            return result

    # Step 2.5: For combo drugs, try first ingredient only
    first_ing = _extract_first_ingredient(cleaned) if cleaned else ""
    if first_ing and first_ing != cleaned:
        inn_result = lookup_by_inn(first_ing, matcher)
        if inn_result:
            inn_result["Match_Type"] = "UK_Combo1st_" + inn_result["Match_Type"]
            return inn_result

    # Step 3: Direct INN lookup with cleaned name
    if cleaned:
        inn_result = lookup_by_inn(cleaned, matcher)
        if inn_result:
            inn_result["Match_Type"] = "UK_INN_" + inn_result["Match_Type"]
            return inn_result

    # Step 4: LLM dict fallback
    llm_inn = (llm_dict.get(uk_name) or "").strip()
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
        "UK resolve: %d total, %d matched (%.1f%%)",
        len(df),
        len(matched),
        len(matched) / max(len(df), 1) * 100,
    )
    df = check_conflicts(df, "generic_name_uk", max_per_id=200, revoke=False)
    return df
