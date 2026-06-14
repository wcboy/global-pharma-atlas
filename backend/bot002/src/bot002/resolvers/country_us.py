"""
resolver_US — Entity Resolution for USA (CMS Medicare Part B ASP).

Strategy (per US_contract.yaml):
  1. USAN→INN synonym bridge (acetaminophen→paracetamol, etc.)
  2. Non-standard classification (vaccine/device/blood → VACCINE_UNMAPPED etc.)
  3. heuristic_matcher with bridged name
  4. NDC → RxNorm (future, not yet implemented)
  5. LLM dict fallback

Target: match_rate >= 80% (from 60.8%)
"""

import logging
import re

import pandas as pd

logger = logging.getLogger(__name__)

# ── US-specific preprocessing ────────────────────────────────────────────────

# Vaccine / device / blood product keywords (non-standard drugs)
_VACCINE_KEYWORDS = re.compile(
    r"\b(vaccine|influenza\s+virus|hepatitis\s+[ab]\b|measles|mumps|rubella"
    r"|varicella|pneumococcal|meningococcal|rabies|typhoid|yellow\s+fever"
    r"|zoster|rotavirus|diphtheria|tetanus|pertussis|polio|bcg)\b",
    re.IGNORECASE,
)

_DEVICE_KEYWORDS = re.compile(
    r"\b(dme|device|catheter|tubing|pump\s+rental|wheelchair|supply"
    r"|bandage|splint|brace|prosthetic|orthotic)\b",
    re.IGNORECASE,
)

_BLOOD_KEYWORDS = re.compile(
    r"\b(blood\s+factor|factor\s+viii|factor\s+ix|antihemophilic"
    r"|plasma\s+protein|immune\s+globulin|albumin\s+human"
    r"|antithrombin|fibrinogen)\b",
    re.IGNORECASE,
)


def classify_us_nonstandard(name: str):
    """
    Classify US non-standard products.
    Returns UNMAPPED tag or None for standard drugs.
    """
    if _VACCINE_KEYWORDS.search(name):
        return "VACCINE_UNMAPPED"
    if _DEVICE_KEYWORDS.search(name):
        return "DEVICE_UNMAPPED"
    if _BLOOD_KEYWORDS.search(name):
        return "COMBO_UNMAPPED"  # blood products in existing taxonomy
    return None


# US salt/suffix patterns to strip for cleaner INN matching
_US_SALT_SUFFIXES = re.compile(
    r"\b(hydrochloride|hcl|sodium|sulfate|acetate|chloride|phosphate"
    r"|tartrate|mesylate|maleate|fumarate|besylate|dihydrate"
    r"|succinate|citrate|bromide|nitrate|lactate|gluconate)\b",
    re.IGNORECASE,
)

_US_DOSAGE_FORMS = re.compile(
    r"\b(injection|solution|suspension|inhalation|ophthalmic"
    r"|concentrate|extended.release|for\s+injection|in\s+dextrose"
    r"|in\s+sodium\s+chloride|in\s+saline|preservative.free"
    r"|pf\b|lyophilized)\b",
    re.IGNORECASE,
)

_US_STRENGTH = re.compile(
    r"\b\d+(\.\d+)?(\s*%|\s*mg(/ml)?|\s*mcg(/ml)?|\s*meq(/ml)?|\s*ml" r"|\s*units?(/ml)?|\s*gm?)\b",
    re.IGNORECASE,
)


def preprocess_us_name(name: str) -> str:
    """
    Strip US-specific salt suffixes, dosage forms, and strengths
    to extract the core INN/generic name for matching.
    e.g. 'Ondansetron HCl' → 'ondansetron'
         'Dextrose 50%'    → 'dextrose'
         'GLYCOPYRROLATE INJECTION' → 'glycopyrrolate'
    """
    cleaned = _US_SALT_SUFFIXES.sub("", name)
    cleaned = _US_DOSAGE_FORMS.sub("", cleaned)
    cleaned = _US_STRENGTH.sub("", cleaned)
    # Collapse whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    # Remove trailing commas and parens
    cleaned = re.sub(r"[,()]+$", "", cleaned).strip()
    return cleaned


# ── Resolve functions ────────────────────────────────────────────────────────


def resolve(row: dict, matcher, llm_dict: dict) -> dict:
    """
    Resolve a single US row to a Drug_ID.
    """
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_inn
    from bot002.resolvers.synonym import resolve_usan

    raw_name = str(row.get("generic_name_us") or "").strip()

    # Step 0: Non-standard classification
    tag = classify_us_nonstandard(raw_name)
    if tag:
        return {
            "Drug_ID": tag,
            "Match_Type": "US_Nonstandard",
            "Confidence": 0.0,
            "Matched_Name": None,
        }

    # Step 1: USAN→INN bridge (raw name)
    bridged = resolve_usan(raw_name)
    if bridged != raw_name.lower().strip():
        # Try the INN form first
        inn_result = lookup_by_inn(bridged, matcher)
        if inn_result:
            inn_result["Match_Type"] = "USAN_Bridge_" + inn_result["Match_Type"]
            return inn_result

    # Step 2: Standard heuristic matching (raw name)
    result = matcher.match_row(row, "US")
    if result.get("Drug_ID"):
        return result

    # Step 2.5: Clean name (strip salts, dosage forms, strength) then retry
    cleaned = preprocess_us_name(raw_name)
    if cleaned and cleaned.lower() != raw_name.lower():
        # Try USAN bridge on cleaned name
        bridged_clean = resolve_usan(cleaned)
        inn_result = lookup_by_inn(bridged_clean, matcher)
        if inn_result:
            inn_result["Match_Type"] = "US_Clean_USAN_" + inn_result["Match_Type"]
            return inn_result
        # Try direct INN lookup on cleaned name
        inn_result = lookup_by_inn(cleaned, matcher)
        if inn_result:
            inn_result["Match_Type"] = "US_Clean_" + inn_result["Match_Type"]
            return inn_result

    # Step 3: LLM dict fallback
    llm_inn = (llm_dict.get(raw_name) or "").strip()
    if llm_inn:
        inn_result = lookup_by_inn(llm_inn, matcher)
        if inn_result:
            inn_result["Match_Type"] = "LLM_Dict_" + inn_result["Match_Type"]
            return inn_result

    # Step 3.5: LLM dict with cleaned name
    if cleaned and cleaned != raw_name:
        llm_inn_clean = (llm_dict.get(cleaned) or llm_dict.get(cleaned.upper()) or "").strip()
        if llm_inn_clean:
            inn_result = lookup_by_inn(llm_inn_clean, matcher)
            if inn_result:
                inn_result["Match_Type"] = "LLM_Dict_Clean_" + inn_result["Match_Type"]
                return inn_result

    return dict(UNMATCHED_RESULT)


def resolve_batch(
    df: pd.DataFrame,
    matcher,
    llm_dict: dict,
) -> pd.DataFrame:
    """Resolve all US rows."""
    from bot002.resolvers.base import check_conflicts

    results = df.apply(lambda row: resolve(row, matcher, llm_dict), axis=1)
    result_df = pd.DataFrame(results.tolist())
    df = pd.concat([df.reset_index(drop=True), result_df], axis=1)

    # Separate non-standard from drug matches
    nonstandard_tags = {"VACCINE_UNMAPPED", "DEVICE_UNMAPPED", "COMBO_UNMAPPED"}
    drug_mask = ~df["Drug_ID"].isin(nonstandard_tags)
    drugs = df[drug_mask]
    matched = drugs[drugs["Drug_ID"].notna()]

    logger.info(
        "US resolve: %d total, %d non-standard, %d drug matched (%.1f%%)",
        len(df),
        (~drug_mask).sum(),
        len(matched),
        len(matched) / max(len(drugs), 1) * 100,
    )

    df = check_conflicts(df, "generic_name_us", max_per_id=200, revoke=False)
    return df
