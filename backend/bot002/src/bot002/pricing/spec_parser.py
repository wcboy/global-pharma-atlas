"""
spec_parser.py — Drug specification string parser.

Extracts (value, unit, is_liquid) from diverse international drug spec formats.
Pure functions only — no I/O, no side-effects, no pandas dependency.

Supported patterns (in priority order):
    A: Ratio      "100ml:10g"         → 10000 mg
    B: Conc       "25mg/mL"           → 25 mg (per mL)
    C: Simple     "250mg" / "0.5g"    → 250/500 mg
    D: Percent    "0.9%" / "1.5%"     → 0.9 / 1.5  %
    E: Units      "10万单位" / "50万IU" → 100000 / 500000  u
    F: Bare num   "250"               → 250  implicit_mg

Country pre-processing hooks:
    JP: NFKC normalization (full-width → half-width)
    FR: comma → dot decimal (0,9 → 0.9)
    KR: strip Korean parenthetical dosing info
    CN: Chinese unit mapping (克→g, 毫升→ml, 万单位→0000u)
"""

from __future__ import annotations

__version__ = "1.2.0"

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class SpecResult:
    """Parsed specification result."""

    value: float | None  # numeric value (mg-equivalent where possible)
    unit: str | None  # mg, ml, u, %, implicit_mg
    is_liquid: bool  # True if liquid formulation detected
    method: str | None  # PatternA..F or None


# ── Unit conversion table ────────────────────────────────────────────────────

_UNIT_TO_MG: dict[str, float] = {
    "mg": 1.0,
    "g": 1000.0,
    "gm": 1000.0,
    "kg": 1_000_000.0,
    "mcg": 0.001,
    "ug": 0.001,
    "µg": 0.001,
    "μg": 0.001,
    "microg": 0.001,
    "microgram": 0.001,
    "micrograms": 0.001,
    "nanogram": 0.000001,
    "nanograms": 0.000001,
    "ng": 0.000001,
}

# Units that pass through as-is (no mg conversion)
_PASSTHROUGH_UNITS = {
    "meq": "meq",
    "mmol": "mmol",
    "cc": "ml",  # cc is equivalent to ml
    "dose": "dose",
    "each": "each",
}

_LIQUID_UNITS = {"ml", "l", "dl"}
_LIQUID_KEYWORDS = {
    "injection",
    "solution",
    "sol",
    "inj",
    "infusion",
    "syrup",
    "suspension",
    "susp",
    "collyre",
    "shampoo",
    "drops",
    "eye",
    "otic",
    "nasal",
    "spray",
}

_UNIT_KEYWORDS = {"iu", "unit", "units", "u", "万单位", "万iu"}

# ── Country pre-processing ───────────────────────────────────────────────────

# KR: Pattern to match Korean text in parentheses, e.g. (1회/1일)
_KR_KOREAN_PAREN = re.compile(r"\([^)]*[\uac00-\ud7a3]+[^)]*\)")

# CN: Chinese unit mappings
_CN_UNIT_MAP = [
    (re.compile(r"毫升"), "ml"),
    (re.compile(r"毫克"), "mg"),
    (re.compile(r"微克"), "mcg"),
    (re.compile(r"克"), "g"),
    (re.compile(r"升"), "L"),
]

# CN: Narrative spec extraction (e.g. '以卵泡刺激素效价计75单位')
_CN_NARRATIVE = re.compile(r"(?:效价计|计)(\d+(?:\.\d+)?)\s*(单位|[Ii][Uu]|[mM][gG]|[gG])")
_CN_WAN_POTENCY = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*万\s*(单位|[Ii][Uu]|u)",
    re.IGNORECASE,
)
_SCIENTIFIC_POTENCY = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*[×xX*]\s*10\s*(?:\^|[Ee])\s*(\d+)\s*" r"(I\.?U\.?|iu|units?|u|单位)",
    re.IGNORECASE,
)

# JP: Japanese unit mappings (applied after NFKC)
_JP_UNIT_MAP = [
    (re.compile(r"万単位"), "0000u"),
    (re.compile(r"単位"), "u"),
]

# KR: Korean-specific unit mappings
_KR_UNIT_MAP = [
    (re.compile(r"㎍"), "mcg"),  # U+338D SQUARE MU G
    (re.compile(r"단위"), "u"),  # Korean for 'unit'
]

# IT: Thousands separator normalizer (3.000MG → 3000MG, 4.500UI → 4500UI)
# Must apply BEFORE comma→dot to avoid confusing 3.000 as 3.0
_IT_THOUSANDS = re.compile(r"(\d{1,3})\.(\d{3})(?=\s*(?:MG|MCG|ML|UI|G)\b)", re.IGNORECASE)


def _preprocess(spec: str, country: str) -> str:
    """Apply country-specific pre-processing to spec string."""
    if not spec:
        return ""

    spec = _SCIENTIFIC_POTENCY.sub(_expand_scientific_potency, spec)

    # JP: Full-width → half-width + Japanese unit mapping + comma thousands strip
    if country == "JP":
        spec = unicodedata.normalize("NFKC", spec)
        for pat, repl in _JP_UNIT_MAP:
            spec = pat.sub(repl, spec)
        # Remove thousands separator commas (1,110MBq → 1110MBq)
        spec = re.sub(r"(\d),(\d)", r"\1\2", spec)

    # IT: Fix thousands separator BEFORE comma→dot (3.000MG → 3000MG)
    if country == "IT":
        spec = _IT_THOUSANDS.sub(lambda m: m.group(1) + m.group(2), spec)

    # FR/IT: European comma decimal
    if country in ("FR", "IT"):
        spec = spec.replace(",", ".")

    # DE: German comma decimal (BUPRENORATIOPHARM 5,04)
    if country == "DE":
        # Only replace comma when it's between digits (not thousands separator)
        spec = re.sub(r"(\d),(\d)", r"\1.\2", spec)

    # KR: Remove Korean parenthetical info + Korean unit mapping
    if country == "KR":
        spec = _KR_KOREAN_PAREN.sub("", spec)
        for pat, repl in _KR_UNIT_MAP:
            spec = pat.sub(repl, spec)

    # CN: Map Chinese units to Latin equivalents
    if country == "CN":
        # Try narrative extraction first
        m = _CN_NARRATIVE.search(spec)
        if m:
            val_str, unit_str = m.group(1), m.group(2)
            unit_map = {
                "单位": "u",
                "mg": "mg",
                "Mg": "mg",
                "MG": "mg",
                "g": "g",
                "G": "g",
                "iu": "IU",
                "IU": "IU",
            }
            mapped = unit_map.get(unit_str, unit_str)
            spec = f"{val_str}{mapped}"
        else:
            spec = _CN_WAN_POTENCY.sub(_expand_cn_wan_potency, spec)
            for pat, repl in _CN_UNIT_MAP:
                spec = pat.sub(repl, spec)

    return spec.strip()


def _expand_scientific_potency(match: re.Match[str]) -> str:
    coefficient = _safe_float(match.group(1))
    exponent = int(match.group(2))
    unit = match.group(3)
    if coefficient is None:
        return match.group(0)
    value = coefficient * (10**exponent)
    if float(value).is_integer():
        value_text = str(int(value))
    else:
        value_text = f"{value:.12f}".rstrip("0").rstrip(".")
    return f"{value_text}{unit}"


def _expand_cn_wan_potency(match: re.Match[str]) -> str:
    value = _safe_float(match.group(1))
    unit = match.group(2)
    if value is None:
        return match.group(0)
    expanded = value * 10_000.0
    if float(expanded).is_integer():
        value_text = str(int(expanded))
    else:
        value_text = f"{expanded:.12f}".rstrip("0").rstrip(".")
    normalized_unit = "u" if unit == "单位" else unit
    return f"{value_text}{normalized_unit}"


# ── Detection helpers ────────────────────────────────────────────────────────


def _detect_liquid(spec_lower: str) -> bool:
    """Detect if the specification indicates a liquid formulation."""
    for kw in _LIQUID_KEYWORDS:
        if kw in spec_lower:
            return True
    # Check for volume-denominator patterns like /ml, /5ml
    if re.search(r"/\s*\d*\s*ml\b", spec_lower):
        return True
    return False


def _safe_float(s: str) -> float | None:
    """Convert string to float, returning None on failure."""
    if not s:
        return None
    try:
        val = float(s)
        if val < 0 or val > 1e12:  # sanity bounds
            return None
        return val
    except (ValueError, OverflowError):
        return None


def _convert_to_mg(value: float, unit: str) -> tuple[float, str]:
    """Convert value+unit to mg-equivalent where applicable.

    Returns (converted_value, normalized_unit).
    Liquid units (ml) passed through as-is.
    """
    unit_lower = unit.lower().strip()

    if unit_lower in _UNIT_TO_MG:
        return value * _UNIT_TO_MG[unit_lower], "mg"

    if unit_lower in _LIQUID_UNITS:
        return value, "ml"

    if unit_lower in _UNIT_KEYWORDS or unit_lower.startswith("iu"):
        return value, "u"

    if unit_lower == "%":
        return value, "%"

    # Unknown unit — return as-is with mg assumption
    return value, "mg"


# ── Pattern matchers (each returns SpecResult or None) ───────────────────────

# Pattern A: Ratio — "100ml:10g", "2ml:2mg", "250ml:25g"
_NUM = r"(?:\d+(?:\.\d+)?|\.\d+)"

_PAT_A = re.compile(
    rf"({_NUM})\s*(ml|l)\s*[:：]\s*({_NUM})\s*(g|mg|mcg|µg|ug)",
    re.IGNORECASE,
)


def _try_pattern_a(spec: str, is_liq: bool) -> SpecResult | None:
    m = _PAT_A.search(spec)
    if not m:
        return None
    volume = _safe_float(m.group(1))
    active_val = _safe_float(m.group(3))
    active_unit = m.group(4).lower()
    if volume is None or active_val is None:
        return None
    mg_val, _ = _convert_to_mg(active_val, active_unit)
    return SpecResult(value=mg_val, unit="mg", is_liquid=True, method="PatternA")


# Pattern B: Concentration — "25mg/mL", "50mg/5ml", "1mg/1ml"
_PAT_B = re.compile(
    rf"({_NUM})\s*(mg|g|mcg|µg|μg|ug|microg|microgram|micrograms|nanogram|nanograms|ng)\s*/\s*({_NUM})?\s*(ml|l)(?![a-zA-Z])",
    re.IGNORECASE,
)


def _try_pattern_b(spec: str, is_liq: bool) -> SpecResult | None:
    m = _PAT_B.search(spec)
    if not m:
        return None
    numerator = _safe_float(m.group(1))
    num_unit = m.group(2)
    if numerator is None:
        return None
    mg_val, norm_unit = _convert_to_mg(numerator, num_unit)
    return SpecResult(value=mg_val, unit=norm_unit, is_liquid=True, method="PatternB")


# Pattern D: Percentage — "0.9%", "1.5%", "3%"
# (Before Pattern C to avoid "3%" being parsed as bare number)
_PAT_D = re.compile(rf"({_NUM})\s*%")


def _try_pattern_d(spec: str, is_liq: bool) -> SpecResult | None:
    m = _PAT_D.search(spec)
    if not m:
        return None
    val = _safe_float(m.group(1))
    if val is None:
        return None
    return SpecResult(value=val, unit="%", is_liquid=is_liq, method="PatternD")


# Pattern E: Unit-based — "50万IU", "10万単位", "500000IU", "100u", "4.500UI", "900I.U"
_PAT_E_WAN = re.compile(rf"({_NUM})\s*万\s*(単位|单位|[Ii][Uu]|u)", re.IGNORECASE)
_PAT_E_IU = re.compile(
    rf"({_NUM})\s*" r"(I\.?U\.?|iu|units?|UI|K\.?I\.?U\.?|KIU|JAU|MBq|IR)(?![a-zA-Z])",
    re.IGNORECASE,
)
_PAT_E_U = re.compile(rf"({_NUM})\s*[Uu](?![a-zA-Z])")  # U/u not followed by letters (avoids ug/ul)


def _try_pattern_e(spec: str, is_liq: bool) -> SpecResult | None:
    # 万 (10000) multiplier
    m = _PAT_E_WAN.search(spec)
    if m:
        val = _safe_float(m.group(1))
        if val is not None:
            return SpecResult(value=val * 10000, unit="u", is_liquid=is_liq, method="PatternE")

    # Standard IU / units
    m = _PAT_E_IU.search(spec)
    if m:
        val = _safe_float(m.group(1))
        if val is not None:
            return SpecResult(value=val, unit="u", is_liquid=is_liq, method="PatternE")

    # Bare U (uppercase only, to avoid matching unit abbreviations)
    m = _PAT_E_U.search(spec)
    if m:
        val = _safe_float(m.group(1))
        if val is not None:
            return SpecResult(value=val, unit="u", is_liquid=is_liq, method="PatternE")

    return None


# Pattern C: Simple — "250mg", "0.5g", "100mcg", "1.8ml"
# Use (?![a-zA-Z]) instead of \b to handle cases like '1mg1錠' where digit follows unit
_PAT_C = re.compile(
    rf"({_NUM})\s*(mg|gm|g|kg|mcg|µg|μg|ug|microg|microgram|micrograms|nanogram|nanograms|ng|ml|l|dl|meq|mmol|cc|dose|each)(?![a-zA-Z])",
    re.IGNORECASE,
)


def _try_pattern_c(spec: str, is_liq: bool) -> SpecResult | None:
    m = _PAT_C.search(spec)
    if not m:
        return None
    val = _safe_float(m.group(1))
    raw_unit = m.group(2)
    if val is None:
        return None
    raw_lower = raw_unit.lower()
    # Check for passthrough units (meq, mmol, cc, dose, each)
    if raw_lower in _PASSTHROUGH_UNITS:
        passthrough_unit = _PASSTHROUGH_UNITS[raw_lower]
        final_liq = is_liq or (passthrough_unit in _LIQUID_UNITS) or (raw_lower == "cc")
        return SpecResult(value=val, unit=passthrough_unit, is_liquid=final_liq, method="PatternC")
    converted_val, norm_unit = _convert_to_mg(val, raw_unit)
    final_liq = is_liq or (raw_lower in _LIQUID_UNITS)
    return SpecResult(value=converted_val, unit=norm_unit, is_liquid=final_liq, method="PatternC")


# Pattern F: Bare number — "250", "0.5"
_PAT_F = re.compile(rf"^[\s]*({_NUM})[\s]*$")


def _try_pattern_f(spec: str, is_liq: bool) -> SpecResult | None:
    m = _PAT_F.match(spec)
    if not m:
        return None
    val = _safe_float(m.group(1))
    if val is None:
        return None
    return SpecResult(value=val, unit="implicit_mg", is_liquid=is_liq, method="PatternF")


# ── Main API ─────────────────────────────────────────────────────────────────

_NONE_RESULT = SpecResult(value=None, unit=None, is_liquid=False, method=None)

_PATTERN_CHAIN = [
    _try_pattern_a,  # Ratio (highest specificity)
    _try_pattern_b,  # Concentration
    _try_pattern_e,  # Unit-based (before C to avoid IU being parsed as bare number)
    _try_pattern_d,  # Percentage
    _try_pattern_c,  # Simple mg/g/mcg
    _try_pattern_f,  # Bare number (lowest specificity)
]


def parse_specification(spec_str: str | None, country: str = "") -> SpecResult:
    """Parse a drug specification string into structured data.

    Args:
        spec_str: Raw specification string from source data.
        country: ISO country code (AU/CN/DE/FR/IT/JP/KR/TW/UK/US)
                 for country-specific pre-processing.

    Returns:
        SpecResult with value, unit, is_liquid, and method fields.
        Returns SpecResult(None, None, False, None) if parsing fails.

    Examples:
        >>> parse_specification("250mg")
        SpecResult(value=250.0, unit='mg', is_liquid=False, method='PatternC')

        >>> parse_specification("100ml:10g", country="CN")
        SpecResult(value=10000.0, unit='mg', is_liquid=True, method='PatternA')

        >>> parse_specification("0,9 MG/ML", country="FR")
        SpecResult(value=0.9, unit='mg', is_liquid=True, method='PatternB')
    """
    if not spec_str or not isinstance(spec_str, str):
        return _NONE_RESULT

    spec_str = spec_str.strip()
    if not spec_str:
        return _NONE_RESULT

    # Country-specific pre-processing
    processed = _preprocess(spec_str, country.upper())
    if not processed:
        return _NONE_RESULT

    # Detect liquid from full context
    is_liq = _detect_liquid(processed.lower())

    # Try each pattern in priority order
    for pattern_fn in _PATTERN_CHAIN:
        result = pattern_fn(processed, is_liq)
        if result is not None:
            return result

    return _NONE_RESULT
