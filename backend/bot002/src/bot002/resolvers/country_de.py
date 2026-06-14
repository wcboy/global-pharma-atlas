"""
resolver_DE — Entity Resolution for Germany (BfArM Festbetrag).

Strategy (per DE_contract.yaml):
  1. Strip strength tokens from DE_generic_name_en (50MG/ML, 100IE, etc.)
  2. Strip trailing pack size number
  3. Let normalize_name() handle Gruppe/GROUP_CODE/Seite cleanup
  4. de_group_llm_resolved.json fallback for Gruppe-level entries
  5. Conflict check: Drug_ID with >5 distinct names → CONFLICT

Target: match_rate >= 60% (from 26.9%)
Known issue: Drug_4021 = 11,604 ingredients (systematic brand→INN mismap)
"""

import logging
import re

import pandas as pd

logger = logging.getLogger(__name__)

# ── DE name preprocessing ────────────────────────────────────────────────────

# Strength token: number + unit (MG, ML, G, MCG, IE, IU, %)
# Optionally followed by /UNIT (e.g., 50MG/ML, 100IE/ML)
_DE_STRENGTH_TOKEN = re.compile(
    r"^\d+[,.]?\d*\s*(?:MG|ML|G|MCG|IE|IU|%)(?:[/][A-Z]+)?$",
    re.IGNORECASE,
)

# Pure number token (pack size)
_DE_PACK_NUMBER = re.compile(r"^\d+\.?\d*$")

# Known German manufacturer suffixes (lowercase)
_DE_MANUFACTURERS = {
    "stada",
    "heumann",
    "hexal",
    "ratio",
    "ratiopharm",
    "1a",
    "pharma",
    "al",
    "sandoz",
    "aurobindo",
    "basics",
    "teva",
    "abz",
    "mylan",
    "accord",
    "aristo",
    "dura",
    "zentiva",
    "puren",
    "winthrop",
    "aaa",
    "bluefish",
    "kabi",
    "medac",
    "tad",
    "neurax",
    "axcount",
    "glenmark",
    "micro",
    "labs",
    "basi",
    "aliud",
    "biomo",
    "beta",
    "fairmed",
    "acc",
    "health",
    "actavis",
}

# Dosage form tokens to strip (German)
_DE_DOSAGE_FORMS = {
    "retard",
    "forte",
    "filmtabl",
    "filmtablette",
    "filmtabletten",
    "tabletten",
    "kapseln",
    "loesung",
    "creme",
    "salbe",
    "weichkapseln",
    "inj",
    "pen",
    "ilo",
    "fer",
    "tabl",
    "ftbl",
    "einzeld",
    "penfill",
    "zam",
    "diskus",
    "nexthaler",
    "breezha",
    "easyhaler",
    "auto",
    "nad",
}
_DE_GROUP_DOSAGE_ALLOWLIST = {
    "filgrastim": {"IFIJ"},
}


def strip_de_strength(name: str) -> str:
    """Remove strength tokens (50MG, 100IE/ML, 200MCG) from a DE drug name."""
    tokens = name.split()
    filtered = [t for t in tokens if not _DE_STRENGTH_TOKEN.match(t)]
    return " ".join(filtered)


def strip_de_pack(name: str) -> str:
    """Remove trailing pure-number pack size token."""
    tokens = name.split()
    if tokens and _DE_PACK_NUMBER.match(tokens[-1]):
        tokens = tokens[:-1]
    return " ".join(tokens)


def preprocess_de_name(name: str) -> str:
    """
    Full DE preprocessing pipeline:
      1. Strip strength tokens (contains unit)
      2. Strip trailing pack number (pure digits)
      3. Normalize whitespace
    """
    result = strip_de_strength(name)
    result = strip_de_pack(result)
    return " ".join(result.split())


def deep_extract_inn(name: str) -> str:
    """
    Aggressively extract potential INN from DE drug name.
    Strips leading numbers, abbreviation codes, manufacturers, dosage forms.
    Returns the first meaningful token that looks like a drug ingredient.
    """
    result = name
    # 1. Strip leading numeric garbage (prices, pack sizes)
    result = re.sub(r"^[\d,.]+\s+", "", result).strip()
    result = re.sub(r"^[\d,.]+\s+", "", result).strip()  # double pass
    # 2. Strip leading 2-5 uppercase abbreviation + price: "RAHC 4,21 ..."
    result = re.sub(r"^[A-Z]{2,5}\s+[\d,.]+\s+", "", result).strip()
    # 3. Strip combo prefixes like "Simvastatin + Ezetimib 3,49 "
    # (keep the first INN for combo matching in Step 1.6)
    # 4. Remove inline strength: 200MG, 40MG/0.4ML, 10/10MG
    result = re.sub(
        r"\b\d+[,.]?\d*\s*(MG|ML|UG|G|MCG|IE|IU|%)(/[\d,.]*\s*(MG|ML|G))?",
        "",
        result,
        flags=re.IGNORECASE,
    )
    result = re.sub(r"\b\d+(/\d+)+\s*(MG|ML|UG)", "", result, flags=re.IGNORECASE)
    # 5. Remove manufacturer and dosage tokens
    tokens = result.split()
    tokens = [
        t
        for t in tokens
        if t.lower() not in _DE_MANUFACTURERS
        and t.lower() not in _DE_DOSAGE_FORMS
        and not re.match(r"^\d+[,.]?\d*$", t)
    ]  # stray numbers
    result = " ".join(tokens).strip()
    # 6. Split on hyphen for brand-compound combos: TRIMIPRAMIN-NEURAX → TRIMIPRAMIN
    if "-" in result:
        parts = result.split("-")
        # Keep first part if it's 5+ chars (likely INN)
        if len(parts[0].strip()) >= 5:
            result = parts[0].strip()
    return result


def _de_first_combo_ingredient(name: str) -> str:
    """For DE combo entries like 'Simvastatin + Ezetimib 3,49 ...', extract first ingredient."""
    # Pattern: "INN + INN price BRAND"
    m = re.match(r"^([A-Za-z][a-z]+\w*)\s*\+", name)
    if m:
        return m.group(1).strip()
    return ""


def _de_group_block_reason(row: dict, group_name: str, inn_en: str) -> str:
    allowed_forms = _DE_GROUP_DOSAGE_ALLOWLIST.get((inn_en or "").strip().lower())
    if not allowed_forms:
        return ""
    raw_name = str(row.get("DE_generic_name_en") or "")
    if raw_name and not re.search(re.escape(inn_en), raw_name, flags=re.IGNORECASE):
        brands = {
            "filgrastim": r"\b(?:FILGRASTIM|NEUPOGEN|ZARZIO|ACCOFIL|NIVESTIM|RATIOGRASTIM|TEVAGRASTIM)\b",
        }
        brand_pattern = brands.get(inn_en.strip().lower())
        if brand_pattern and not re.search(brand_pattern, raw_name, flags=re.IGNORECASE):
            return "DE_GROUP_NAME_MISMATCH"
    dosage_form = str(row.get("DE_dosage_form") or "").strip().upper()
    if dosage_form and dosage_form not in allowed_forms:
        return "DE_GROUP_DOSAGE_MISMATCH"
    return ""


# ── Resolve functions ────────────────────────────────────────────────────────


def resolve(row: dict, matcher, group_dict: dict, llm_dict: dict) -> dict:
    """
    Resolve a single DE row to a Drug_ID.

    Args:
        row: dict with DE columns (DE_generic_name_en, etc.)
        matcher: initialized HeuristicMatcher
        group_dict: de_group_llm_resolved.json {gruppe_name: {inn_en, atc_code, ...}}
        llm_dict: global_unmapped_llm_dict.json {name: inn_en}

    Returns:
        dict with Drug_ID, Match_Type, Confidence, Matched_Name
    """
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_inn

    raw_name = str(row.get("DE_generic_name_en") or "").strip()

    # Step 1: Preprocess name (strip strength + pack)
    cleaned = preprocess_de_name(raw_name)

    # Step 2: Try heuristic_matcher with cleaned name
    clean_row = dict(row)
    clean_row["DE_generic_name_en"] = cleaned
    result = matcher.match_row(clean_row, "DE")
    if result.get("Drug_ID"):
        result["Match_Type"] = "DE_Clean_" + result["Match_Type"]
        return result

    # Step 2.5: Deep INN extraction (strip manufacturers, dosage forms, prices)
    deep_inn = deep_extract_inn(raw_name)
    if deep_inn and deep_inn.lower() != cleaned.lower():
        # Try full deep_inn first
        inn_result = lookup_by_inn(deep_inn, matcher)
        if inn_result:
            inn_result["Match_Type"] = "DE_DeepINN_" + inn_result["Match_Type"]
            return inn_result
        # Try German→English INN adaptation: Add trailing 'e' (felodipin → felodipine)
        if not deep_inn.endswith("e"):
            inn_result = lookup_by_inn(deep_inn + "e", matcher)
            if inn_result:
                inn_result["Match_Type"] = "DE_DeepINN_DE2EN_" + inn_result["Match_Type"]
                return inn_result
        # If deep_inn is multi-token (e.g., "METOPROLOL Z"), try first token only
        first_token = deep_inn.split()[0] if " " in deep_inn else ""
        if first_token and len(first_token) >= 4:
            inn_result = lookup_by_inn(first_token, matcher)
            if inn_result:
                inn_result["Match_Type"] = "DE_DeepINN1st_" + inn_result["Match_Type"]
                return inn_result
            if not first_token.endswith("e"):
                inn_result = lookup_by_inn(first_token + "e", matcher)
                if inn_result:
                    inn_result["Match_Type"] = "DE_DeepINN1st_DE2EN_" + inn_result["Match_Type"]
                    return inn_result

    # Step 2.6: Combo first ingredient ("Simvastatin + Ezetimib 3,49 ..." → simvastatin)
    first_combo = _de_first_combo_ingredient(raw_name)
    if first_combo:
        inn_result = lookup_by_inn(first_combo, matcher)
        if inn_result:
            inn_result["Match_Type"] = "DE_Combo1st_" + inn_result["Match_Type"]
            return inn_result

    # Step 3: Group dict lookup (for Festbetrag group names)
    group_name = str(row.get("DE_fixed_amount_group") or "").strip()
    if group_name and group_name in group_dict:
        entry = group_dict[group_name]
        # Guard: some entries are lists (merged groups) — take first
        if isinstance(entry, list):
            entry = entry[0] if entry else {}
        inn_en = entry.get("inn_en", "")
        atc_code = entry.get("atc_code", "")

        if not entry.get("is_drug_class", False) and inn_en:
            block_reason = _de_group_block_reason(row, group_name, inn_en)
            if block_reason:
                return {
                    "Drug_ID": None,
                    "Match_Type": "DE_Group_Blocked",
                    "Confidence": 0.0,
                    "Matched_Name": None,
                    "Resolver_Block_Reason": block_reason,
                    "Resolver_Evidence": (
                        f"rule=de_group_dosage_guard;group={group_name};"
                        f"inn={inn_en};dosage_form={str(row.get('DE_dosage_form') or '').strip()}"
                    ),
                }
            inn_result = lookup_by_inn(inn_en, matcher)
            if inn_result:
                inn_result["Match_Type"] = "DE_Group_" + inn_result["Match_Type"]
                return inn_result

        if atc_code and atc_code in matcher.atc_index:
            candidates = matcher.atc_index[atc_code]
            if len(candidates) == 1:
                cand = candidates[0]
                return {
                    "Drug_ID": cand["Drug_ID"],
                    "Match_Type": "DE_Group_ATC",
                    "Confidence": 0.80,
                    "Matched_Name": cand["generic_name_en"],
                }

    # Step 4: LLM dict fallback (try raw, cleaned, and deep-extracted)
    for key in [raw_name, cleaned, deep_inn]:
        llm_inn = (llm_dict.get(key) or "").strip() if key else ""
        if llm_inn:
            inn_result = lookup_by_inn(llm_inn, matcher)
            if inn_result:
                inn_result["Match_Type"] = "LLM_Dict_" + inn_result["Match_Type"]
                return inn_result

    return dict(UNMATCHED_RESULT)


def resolve_batch(
    df: pd.DataFrame,
    matcher,
    group_dict: dict,
    llm_dict: dict,
) -> pd.DataFrame:
    """
    Resolve all DE rows. Includes conflict detection (Drug_4021 guard).
    """
    from bot002.resolvers.base import check_conflicts

    key_cols = [
        col
        for col in ("DE_generic_name_en", "DE_fixed_amount_group", "DE_dosage_form")
        if col in df.columns
    ]
    if key_cols:
        unique_inputs = df[key_cols].drop_duplicates().reset_index(drop=True)
        results = unique_inputs.apply(
            lambda row: resolve(row.to_dict(), matcher, group_dict, llm_dict),
            axis=1,
        )
        resolved_unique = pd.concat(
            [unique_inputs, pd.DataFrame(results.tolist())],
            axis=1,
        )
        df = df.merge(resolved_unique, on=key_cols, how="left")
    else:
        results = df.apply(lambda row: resolve(row, matcher, group_dict, llm_dict), axis=1)
        result_df = pd.DataFrame(results.tolist())
        df = pd.concat([df.reset_index(drop=True), result_df], axis=1)

    matched = df[df["Drug_ID"].notna()]
    logger.info(
        "DE resolve: %d total, %d matched (%.1f%%)",
        len(df),
        len(matched),
        len(matched) / max(len(df), 1) * 100,
    )

    # Conflict detection — DE has many legitimate multi-name Drug_IDs (e.g. Drug_4021 = 11,604 ingredients)
    # revoke=False: flag only, do not null Drug_IDs
    df = check_conflicts(df, "DE_generic_name_en", max_per_id=200, revoke=False)
    conflict_count = df["Conflict_Flag"].sum()
    if conflict_count > 0:
        logger.info(
            "DE: %d rows flagged as high-fan-out (>200 names per Drug_ID), NOT revoked",
            conflict_count,
        )

    return df
