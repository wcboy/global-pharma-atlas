"""
resolver_US_NADAC — Entity Resolution for US Medicaid NADAC.

Distinct from `country_us.py` (Medicare Part B ASP) because:
  - Identifier grain is NDC (11-digit) not HCPCS — but ROOT has no NDC index.
  - NADAC `generic_name_us` mixes brand + strength tokens
    (e.g. "TRULICITY 0.75 MG/0.5 ML PEN"), unlike ASP which carries
    cleaner generic names.
  - NADAC covers retail/oral generics; ASP covers physician-administered.
    Heavy overlap of common drugs but the brand-noisier names need
    aggressive preprocessing.

Strategy (mirrors country_us.py's bridge chain, but the "raw name"
heuristic is skipped — it almost never matches because of brand prefixes):
  1. Non-standard classification (vaccine/device/blood)
  2. Strip salts/dosage forms/strengths via preprocess_us_name
  3. USAN→INN bridge on the cleaned name
  4. Direct INN lookup on the cleaned name
  5. LLM dict fallback (cleaned + raw)

Drug_ID space is shared with `country_us.py` so the same drug appears under
both `Country='US'` (Medicare ASP) and `Country='US_NADAC'` (Medicaid NADAC)
with the same Drug_ID — that's what makes the cross-channel comparison
the dashboard surfaces meaningful.
"""

import logging
import re

import pandas as pd

from bot002.resolvers.country_us import classify_us_nonstandard

logger = logging.getLogger(__name__)


# NADAC names follow `<drug-stem> <strength> <dosage-form>` so the stem is
# everything before the first numeric token, with a small list of inline
# release/salt qualifiers stripped along the way.
_NADAC_INLINE_QUALIFIERS = {
    # Release modifiers
    "ER",
    "XR",
    "SR",
    "XL",
    "DR",
    "EC",
    "CR",
    "ODT",
    "SL",
    "IR",
    "LA",
    # Salt suffixes (most common in NADAC)
    "HCL",
    "HYDROCHLORIDE",
    "SODIUM",
    "SULFATE",
    "SULPHATE",
    "ACETATE",
    "PHOSPHATE",
    "CHLORIDE",
    "TARTRATE",
    "MESYLATE",
    "MALEATE",
    "FUMARATE",
    "BESYLATE",
    "DIHYDRATE",
    "SUCCINATE",
    "CITRATE",
    "BROMIDE",
    "NITRATE",
    "LACTATE",
    "GLUCONATE",
    "POTASSIUM",
    "CALCIUM",
    "PIVOXIL",
    "AXETIL",
    "NA",
    "K",
    # Pen/device markers — keep the generic, drop the pen-system token
    "SOLOSTAR",
    "FLEXPEN",
    "FLEXTOUCH",
    "KWIKPEN",
    "AUTOINJECTOR",
}


def preprocess_nadac_name(name: str) -> str:
    """Extract the drug-name stem from a NADAC product string.

    NADAC's `generic_name_us` is shaped like ``<DRUG> [<SALT>] [<ER>] <STRENGTH>
    <FORM>`` (e.g. "BUPROPION HCL XL 150 MG TABLET"). Everything from the first
    numeric token onward is dosage/strength/form noise; before it we strip any
    salt/release-modifier tokens and lowercase the rest.
    """
    if not name:
        return ""
    tokens = name.replace("/", " ").replace("-", " ").split()
    stem: list[str] = []
    for tok in tokens:
        if not tok:
            continue
        if re.match(r"^\d", tok):
            break
        upper = tok.upper().strip(",.()")
        # Salt/release qualifiers are stripped ONLY when they aren't the
        # leading token — otherwise we'd lose drugs that genuinely start with
        # a "salt-shaped" word (POTASSIUM CL, SODIUM FLUORIDE, CALCIUM
        # CARBONATE).
        if upper in _NADAC_INLINE_QUALIFIERS and stem:
            continue
        if len(upper) <= 1:
            continue
        stem.append(tok.lower())
    return " ".join(stem).strip()


def resolve(row: dict, matcher, llm_dict: dict) -> dict:
    """Resolve a single NADAC row to a Drug_ID."""
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_inn
    from bot002.resolvers.synonym import resolve_usan

    raw_name = str(row.get("generic_name_us") or "").strip()

    tag = classify_us_nonstandard(raw_name)
    if tag:
        return {
            "Drug_ID": tag,
            "Match_Type": "US_NADAC_Nonstandard",
            "Confidence": 0.0,
            "Matched_Name": None,
        }

    cleaned = preprocess_nadac_name(raw_name)

    # USAN bridge on cleaned name (NADAC names always have brand+strength
    # noise, so cleaning is mandatory before the matcher will agree)
    if cleaned:
        bridged = resolve_usan(cleaned)
        inn_result = lookup_by_inn(bridged, matcher)
        if inn_result:
            inn_result["Match_Type"] = "NADAC_Clean_USAN_" + inn_result["Match_Type"]
            return inn_result

        inn_result = lookup_by_inn(cleaned, matcher)
        if inn_result:
            inn_result["Match_Type"] = "NADAC_Clean_" + inn_result["Match_Type"]
            return inn_result

    # Heuristic match on raw row (covers occasional clean entries)
    result = matcher.match_row(row, "US")
    if result.get("Drug_ID"):
        result["Match_Type"] = "NADAC_Raw_" + result["Match_Type"]
        return result

    # LLM dict fallback
    for key in (cleaned, raw_name, raw_name.upper(), cleaned.upper() if cleaned else ""):
        if not key:
            continue
        llm_inn = (llm_dict.get(key) or "").strip()
        if not llm_inn:
            continue
        inn_result = lookup_by_inn(llm_inn, matcher)
        if inn_result:
            inn_result["Match_Type"] = "NADAC_LLM_" + inn_result["Match_Type"]
            return inn_result

    return dict(UNMATCHED_RESULT)


def resolve_batch(
    df: pd.DataFrame,
    matcher,
    llm_dict: dict,
) -> pd.DataFrame:
    """Resolve all NADAC rows.

    NADAC is ~2.1M rows but only ~7k unique `generic_name_us` values (weekly
    snapshots × multi-year history → ~313× duplication factor). Resolution is
    a pure function of the name, so we resolve each unique name once and
    broadcast the result back to every row that shares it. That's two orders
    of magnitude faster than ``df.apply``.
    """
    from bot002.resolvers.base import check_conflicts

    unique_names = df["generic_name_us"].fillna("").drop_duplicates().tolist()
    logger.info(
        "US_NADAC resolve: dedup %d rows → %d unique names",
        len(df),
        len(unique_names),
    )

    name_to_result: dict[str, dict] = {}
    for name in unique_names:
        # `resolve` keys on row.get("generic_name_us"); pass a minimal stub
        # so non-standard / matcher / LLM lookups still see the same field.
        name_to_result[name] = resolve({"generic_name_us": name}, matcher, llm_dict)

    # Broadcast back. Build columns vectorised rather than per-row apply.
    keys = df["generic_name_us"].fillna("")
    df = df.reset_index(drop=True)
    df["Drug_ID"] = keys.map(lambda n: name_to_result[n]["Drug_ID"])
    df["Match_Type"] = keys.map(lambda n: name_to_result[n]["Match_Type"])
    df["Confidence"] = keys.map(lambda n: name_to_result[n]["Confidence"])
    df["Matched_Name"] = keys.map(lambda n: name_to_result[n]["Matched_Name"])

    nonstandard_tags = {"VACCINE_UNMAPPED", "DEVICE_UNMAPPED", "COMBO_UNMAPPED"}
    drug_mask = ~df["Drug_ID"].isin(nonstandard_tags)
    drugs = df[drug_mask]
    matched = drugs[drugs["Drug_ID"].notna()]
    logger.info(
        "US_NADAC resolve: %d total, %d non-standard, %d drug matched (%.1f%%)",
        len(df),
        (~drug_mask).sum(),
        len(matched),
        len(matched) / max(len(drugs), 1) * 100,
    )

    # NADAC's drug→SKU fan-out is genuine (each INN maps to thousands of NDC
    # SKUs across pack sizes / manufacturers / brand variants), so the
    # conflict heuristic must be tuned way up and revocation disabled.
    df = check_conflicts(df, "generic_name_us", max_per_id=5000, revoke=False)
    return df
