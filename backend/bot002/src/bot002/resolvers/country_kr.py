"""
resolver_KR — Entity Resolution for South Korea (건강보험심사평가원).

Data structure:
  - KR_Ingredient_Code : Korean HIRA ingredient code (e.g. '100401BIJ')
  - KR_Ingredient_Name : ingredient name – 98.1% English INN, 1.9% Korean (TCM/extracts)
  - KR_Ingredient_Spec : dosage spec (e.g. '10mg', '500mg/5mL')

Strategy:
  1. Regex preprocessing: strip dosage-form parentheticals, salt qualifiers
     e.g. 'acetaminophen encapsulated(as acetaminophen)' → 'acetaminophen'
  2. Phase A – English-direct: cleaned INN → HeuristicMatcher + LLM dict
     Covers ~98% of rows
  3. Phase B – Athena fallback: Korean name → AthenaVocab.search_synonym(lang='ko')
     → translate to English INN → retry Phase A
     Covers the remaining ~1.9% (botanical extracts, TCM)
  4. Conflict detection with lenient ceiling (revoke=False) — KR has unique
     HIRA codes per strength variant so many-to-one is expected and legitimate
"""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# ── Athena DB path ────────────────────────────────────────────────────────────
_ATHENA_SKILL_DIR = (
    Path(__file__).resolve().parent.parent.parent / ".agents" / "skills" / "athena_DB" / "scripts"
)

# ── Korean character detector ─────────────────────────────────────────────────
_KOREAN_RE = re.compile(r"[\uAC00-\uD7A3\u1100-\u11FF\u3130-\u318F]")


def is_korean(text: str) -> bool:
    return bool(_KOREAN_RE.search(text))


# ── Preprocessing ─────────────────────────────────────────────────────────────

# Strip parenthetical qualifiers like "(as acetaminophen)", "(glycine)", "(free acid)"
_PAREN_QUALIFIER = re.compile(r"\s*\([^)]*\)")

# Strip trailing well-known non-INN salt/ester qualifiers
_SALT_QUALIFIERS = re.compile(
    r"\s+(sodium|potassium|calcium|magnesium|hydrochloride|hcl|dihydrate"
    r"|trihydrate|monohydrate|monohydrochloride|mesylate|besylate|tartrate"
    r"|succinate|fumarate|maleate|acetate|nitrate|sulfate|phosphate"
    r"|encapsulated|orotate|tosylate|valproate|citrate|lactate|gluconate"
    r"|anhydrous|bromide|chloride)\s*$",
    re.IGNORECASE,
)

# Korean bracket: "(1회/1일)" style frequency notations
_KR_KOREAN_BRACKET = re.compile(r"\([^)]*[\uAC00-\uD7A3][^)]*\)")


def preprocess_name(raw: str) -> str:
    """
    Clean KR ingredient name to INN-ready string.

    Examples:
        'acetaminophen encapsulated(as acetaminophen)' → 'acetaminophen'
        'abciximab'                                    → 'abciximab'
        'acarbose'                                     → 'acarbose'
    """
    if not raw:
        return ""
    name = raw.strip().lower()
    # Remove Korean frequency brackets first
    name = _KR_KOREAN_BRACKET.sub("", name)
    # Remove parenthetical qualifiers
    name = _PAREN_QUALIFIER.sub("", name).strip()
    # Remove trailing salt qualifiers
    name = _SALT_QUALIFIERS.sub("", name).strip()
    # Collapse whitespace
    name = re.sub(r"\s+", " ", name)
    return name


def _first_ingredient(name: str) -> str:
    """Extract first INN from combo names: 'A + B' or 'A / B' → 'A'."""
    for sep in [" + ", " / ", ", "]:
        if sep in name:
            first = name.split(sep)[0].strip()
            if first:
                return first
    return name


# ── Athena Korean fallback (lazy singleton) ───────────────────────────────────

_athena = None
_athena_cache: dict[str, str | None] = {}


def _get_athena():
    global _athena
    if _athena is not None:
        return _athena
    if not _ATHENA_SKILL_DIR.exists():
        logger.warning("Athena scripts dir not found: %s", _ATHENA_SKILL_DIR)
        return None
    sys.path.insert(0, str(_ATHENA_SKILL_DIR))
    try:
        from athena_api import AthenaVocab

        _athena = AthenaVocab()
        _athena.__enter__()
        logger.info("AthenaVocab initialised for KR Korean fallback")
    except Exception as exc:
        logger.warning("AthenaVocab unavailable: %s", exc)
        _athena = None
    return _athena


def athena_translate_korean(ko_name: str) -> str | None:
    """
    Translate Korean drug name → English concept name via Athena EDI/RxNorm.
    Returns cleaned English INN string or None.
    """
    if ko_name in _athena_cache:
        return _athena_cache[ko_name]

    av = _get_athena()
    if av is None:
        _athena_cache[ko_name] = None
        return None

    try:
        results = av.search_synonym(ko_name, lang="ko")
        for r in results:
            cn = r.get("concept_name", "")
            if cn:
                # Strip trailing dosage info, e.g.
                # "phellinus linteus mycelliun ext. 1.1g(36.667mg/mL)" → "phellinus linteus mycelliun ext."
                en_clean = (
                    re.sub(r"\s+\d[\d.]*\s*(g|mg|mcg|ml|%|iu).*$", "", cn, flags=re.IGNORECASE)
                    .strip()
                    .rstrip(".")
                )
                _athena_cache[ko_name] = en_clean
                return en_clean
    except Exception as exc:
        logger.debug("Athena lookup failed for '%s': %s", ko_name, exc)

    _athena_cache[ko_name] = None
    return None


# ── Core resolver ─────────────────────────────────────────────────────────────


def resolve(row: pd.Series, matcher, llm_dict: dict) -> dict:
    """
    Resolve a single KR row to a Drug_ID.

    Returns dict with: Drug_ID, Match_Type, Confidence, Matched_Name
    """
    from bot002.resolvers.base import UNMATCHED_RESULT, lookup_by_inn

    raw_name = str(row.get("KR_Ingredient_Name") or "").strip()

    # ── Phase A: English-direct (covers 98% of rows) ──────────────────────────
    if raw_name and not is_korean(raw_name):
        clean = preprocess_name(raw_name)

        # A1: Direct INN lookup (handles salt stripping internally)
        result = lookup_by_inn(clean, matcher)
        if result:
            result["Match_Type"] = "KR_INN_Direct"
            return result

        # A2: HeuristicMatcher full match_row
        result = matcher.match_row({"generic_name_en": clean}, "KR")
        if result.get("Drug_ID"):
            result["Match_Type"] = "KR_Heuristic_" + result.get("Match_Type", "Match")
            return result

        # A3: Try first ingredient if combo (e.g. "amoxicillin + clavulanate")
        first = _first_ingredient(clean)
        if first and first != clean:
            result = lookup_by_inn(first, matcher)
            if result:
                result["Match_Type"] = "KR_Combo_INN"
                return result

        # A4: Global LLM dict (brand name → INN translations)
        llm_inn = (llm_dict.get(raw_name) or llm_dict.get(clean) or "").strip()
        if llm_inn:
            result = lookup_by_inn(llm_inn, matcher)
            if result:
                result["Match_Type"] = "KR_LLM_Dict_" + result["Match_Type"]
                return result

        # A5: Unprocessed raw name (last resort: some names are fine as-is)
        if raw_name.lower() != clean:
            result = lookup_by_inn(raw_name.lower(), matcher)
            if result:
                result["Match_Type"] = "KR_Raw_INN"
                return result

        return dict(UNMATCHED_RESULT)

    # ── Phase B: Korean name → Athena translation → retry Phase A ────────────
    if raw_name and is_korean(raw_name):
        en_from_athena = athena_translate_korean(raw_name)

        if en_from_athena:
            clean = preprocess_name(en_from_athena)

            result = lookup_by_inn(clean, matcher)
            if result:
                result["Match_Type"] = "KR_Athena_INN"
                return result

            result = matcher.match_row({"generic_name_en": clean}, "KR")
            if result.get("Drug_ID"):
                result["Match_Type"] = "KR_Athena_Heuristic"
                return result

        # B2: Korean name in LLM dict (pre-translated by a past batch)
        llm_inn = (llm_dict.get(raw_name) or "").strip()
        if llm_inn:
            result = lookup_by_inn(llm_inn, matcher)
            if result:
                result["Match_Type"] = "KR_KO_LLM_Dict"
                return result

        # Truly unmappable Korean (botanical / composite traditional extract)
        return {
            "Drug_ID": "TCM_UNMAPPED",
            "Match_Type": "KR_TCM_Filter",
            "Confidence": 0.0,
            "Matched_Name": None,
        }

    return dict(UNMATCHED_RESULT)


# ── Batch runner ──────────────────────────────────────────────────────────────


def resolve_batch(df: pd.DataFrame, matcher, llm_dict: dict) -> pd.DataFrame:
    """
    Resolve all KR rows.
    Returns df annotated with Drug_ID, Match_Type, Confidence, Matched_Name.
    """
    from bot002.resolvers.base import check_conflicts

    results = df.apply(lambda row: resolve(row, matcher, llm_dict), axis=1)
    result_df = pd.DataFrame(results.tolist())
    df = pd.concat([df.reset_index(drop=True), result_df], axis=1)

    # Stats
    special_tags = {"TCM_UNMAPPED"}
    special = df["Drug_ID"].isin(special_tags).sum()
    chemical = df[~df["Drug_ID"].isin(special_tags)]
    matched = chemical[chemical["Drug_ID"].notna()]

    logger.info(
        "KR resolve: %d total, %d TCM/botanical (%.1f%%), %d chemical matched (%.1f%%)",
        len(df),
        special,
        special / max(len(df), 1) * 100,
        len(matched),
        len(matched) / max(len(chemical), 1) * 100,
    )

    # KR: same INN in multiple strengths → use lenient threshold, no revoke
    df = check_conflicts(df, "KR_Ingredient_Name", max_per_id=200, revoke=False)

    # Teardown Athena connection
    global _athena
    if _athena is not None:
        try:
            _athena.__exit__(None, None, None)
        except Exception:
            pass
        _athena = None

    return df
