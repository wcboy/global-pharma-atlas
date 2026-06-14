#!/usr/bin/env python3
"""
dosage_form_classifier.py — Multi-language dosage form classification engine.

Maps raw dosage form data from 10 countries to a unified standard:
    Dosage_Form_Std: TAB|CAP|INJ|SOL|CRE|OIN|SUP|INH|PATCH|OTHER
    Route_Group:     Oral|Parenteral|Topical|Inhalation|Other
    Is_Liquid:       0|1

Architecture:
    Tier 1 — Native field direct mapping   (CN/TW/DE)
    Tier 2 — Text keyword extraction       (FR/IT/JP/UK/AU)
    Tier 3 — Route abbreviation inference  (US)
    Tier 4 — Fallback to OTHER             (KR / unmatched)

Version: 1.0.0
"""

from __future__ import annotations

__version__ = "1.0.0"

import re
from dataclasses import dataclass

# ═══════════════════════════════════════════════════════════════════════════════
#  Result container
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class DosageFormResult:
    Dosage_Form_Std: str  # TAB|CAP|INJ|SOL|CRE|OIN|SUP|INH|PATCH|OTHER
    Route_Group: str  # Oral|Parenteral|Topical|Inhalation|Other
    Is_Liquid: int  # 0 or 1


RESULT_COLUMNS = ["Dosage_Form_Std", "Route_Group", "Is_Liquid"]


def _cell_str(row: dict, col: str, default: str = "") -> str:
    """Return row[col] as str, coercing NaN/None to default.

    pandas.DataFrame.to_dict() preserves NaN as float, so plain
    `row.get(col, "")` returns NaN when the key exists but value is null,
    breaking downstream `.strip()` / `.upper()` calls. This helper is the
    single safe accessor every classifier uses.
    """
    v = row.get(col, default)
    if v is None:
        return default
    if isinstance(v, float) and v != v:  # NaN is the only float != itself
        return default
    return str(v)


def result_to_dict(r: DosageFormResult) -> dict:
    return {
        "Dosage_Form_Std": r.Dosage_Form_Std,
        "Route_Group": r.Route_Group,
        "Is_Liquid": r.Is_Liquid,
    }


# ═══════════════════════════════════════════════════════════════════════════════
#  Cascade table: Dosage_Form_Std → (Route_Group, Is_Liquid)
# ═══════════════════════════════════════════════════════════════════════════════

_FORM_TO_ROUTE: dict[str, tuple[str, int]] = {
    "TAB": ("Oral", 0),
    "CAP": ("Oral", 0),
    "INJ": ("Parenteral", 1),
    "SOL": ("Oral", 1),
    "CRE": ("Topical", 0),
    "OIN": ("Topical", 0),
    "SUP": ("Other", 0),
    "INH": ("Inhalation", 0),
    "PATCH": ("Topical", 0),
    "OTHER": ("Other", 0),
}


def _build_result(form_std: str) -> DosageFormResult:
    """Build a full DosageFormResult from a Dosage_Form_Std code."""
    route, is_liq = _FORM_TO_ROUTE.get(form_std, ("Other", 0))
    return DosageFormResult(
        Dosage_Form_Std=form_std,
        Route_Group=route,
        Is_Liquid=is_liq,
    )


_OTHER = _build_result("OTHER")


# ═══════════════════════════════════════════════════════════════════════════════
#  Tier 1: CN mapping (305 raw Chinese dosage forms → 10 std)
# ═══════════════════════════════════════════════════════════════════════════════

# Keyword-priority mapping: first match wins. Order matters.
_CN_KEYWORD_MAP: list[tuple[str, str]] = [
    # Injections (must come before generic liquid)
    ("注射", "INJ"),
    ("粉针", "INJ"),
    ("冻干", "INJ"),
    ("输液", "INJ"),
    ("溶媒", "INJ"),
    ("乳状注射", "INJ"),
    ("冲洗剂", "INJ"),
    ("冲洗液", "INJ"),
    # Inhalation
    ("吸入", "INH"),
    ("雾化", "INH"),
    ("气雾", "INH"),
    ("喷雾", "INH"),
    ("鼻喷", "INH"),
    # Patches
    ("贴剂", "PATCH"),
    ("贴片", "PATCH"),
    ("贴膏", "PATCH"),
    ("膏药", "PATCH"),
    # Suppositories
    ("栓剂", "SUP"),
    ("栓", "SUP"),
    ("肛门", "SUP"),
    # Creams
    ("乳膏", "CRE"),
    ("霜", "CRE"),
    ("乳剂", "CRE"),
    ("乳胶", "CRE"),
    # Ointments
    ("软膏", "OIN"),
    ("膏剂", "OIN"),
    ("凝胶", "OIN"),
    # Capsules
    ("胶囊", "CAP"),
    # Tablets
    ("片", "TAB"),
    ("丸", "TAB"),
    ("锭", "TAB"),
    ("咀嚼", "TAB"),
    ("分散", "TAB"),
    ("崩解", "TAB"),
    # Solutions (oral liquid)
    ("口服液", "SOL"),
    ("口服溶液", "SOL"),
    ("口服混悬", "SOL"),
    ("合剂", "SOL"),
    ("糖浆", "SOL"),
    ("滴剂", "SOL"),
    ("酊剂", "SOL"),
    ("口服乳", "SOL"),
    ("液剂", "SOL"),
    ("煎膏", "SOL"),
    ("流浸膏", "SOL"),
    ("颗粒", "SOL"),
    ("冲剂", "SOL"),
    ("散剂", "OTHER"),
    ("搽剂", "OTHER"),
    ("洗剂", "OTHER"),
    ("滴眼", "SOL"),
    ("滴耳", "SOL"),
    ("滴鼻", "SOL"),
    ("眼用", "SOL"),
]


def _classify_cn(row: dict) -> str | None:
    """Classify Chinese dosage forms from CN_dosage_form field."""
    raw = _cell_str(row, "CN_dosage_form").strip()
    if not raw:
        return None
    for keyword, form in _CN_KEYWORD_MAP:
        if keyword in raw:
            return form
    return "OTHER"


# ═══════════════════════════════════════════════════════════════════════════════
#  Tier 1: TW mapping (30 Traditional Chinese dosage forms → 10 std)
# ═══════════════════════════════════════════════════════════════════════════════

_TW_DIRECT_MAP: dict[str, str] = {
    # Tablets
    "錠劑": "TAB",
    "膜衣錠": "TAB",
    "糖衣錠": "TAB",
    "腸溶錠": "TAB",
    "持續性藥效錠": "TAB",
    "持續性藥效膜衣錠": "TAB",
    "持續性膜衣錠": "TAB",
    "口溶錠": "TAB",
    "陰道錠": "TAB",
    # Capsules
    "膠囊劑": "CAP",
    "腸溶膠囊劑": "CAP",
    "持續性藥效膠囊劑": "CAP",
    # Injections
    "注射劑": "INJ",
    "凍晶注射劑": "INJ",
    "乾粉注射劑": "INJ",
    "持續性藥效肌肉注射用懸浮液": "INJ",
    # Solutions
    "口服液劑": "SOL",
    "內服液劑": "SOL",
    "溶液劑": "SOL",
    "液劑": "SOL",
    "懸液劑": "SOL",
    "滴劑": "SOL",
    "洗劑": "SOL",
    # Creams
    "乳膏劑": "CRE",
    # Ointments
    "軟膏劑": "OIN",
    "外用凝膠劑": "OIN",
    # Suppositories
    "栓劑": "SUP",
    # Topical
    "外用液劑": "OTHER",
    "外用懸液劑": "OTHER",
    "外用粉劑": "OTHER",
}

_TW_KEYWORD_MAP: list[tuple[str, str]] = [
    ("注射", "INJ"),
    ("錠", "TAB"),
    ("膠囊", "CAP"),
    ("液", "SOL"),
    ("乳膏", "CRE"),
    ("軟膏", "OIN"),
    ("栓", "SUP"),
    ("吸入", "INH"),
    ("貼片", "PATCH"),
]


def _classify_tw(row: dict) -> str | None:
    """Classify TW dosage forms from TW_Dosage_Form field."""
    raw = _cell_str(row, "TW_Dosage_Form").strip()
    if not raw:
        return None
    # Direct map first
    if raw in _TW_DIRECT_MAP:
        return _TW_DIRECT_MAP[raw]
    # Keyword fallback
    for keyword, form in _TW_KEYWORD_MAP:
        if keyword in raw:
            return form
    return "OTHER"


# ═══════════════════════════════════════════════════════════════════════════════
#  Tier 1: DE mapping (74 German abbreviation codes → 10 std)
# ═══════════════════════════════════════════════════════════════════════════════

_DE_CODE_MAP: dict[str, str] = {
    # Tablets
    "TAB": "TAB",
    "FTBL": "TAB",
    "FTBM": "TAB",
    "KTAB": "TAB",
    "STABL": "TAB",
    "BTAB": "TAB",
    "LTAB": "TAB",
    "RTAB": "TAB",
    "STAB": "TAB",
    "DRAG": "TAB",
    "SUTA": "TAB",
    "PAST": "TAB",
    "KGUM": "TAB",
    "LUTA": "TAB",
    "BRTAB": "TAB",
    "TBLM": "TAB",
    # Capsules
    "KAPS": "CAP",
    "KAPR": "CAP",
    "KAPM": "CAP",
    "HKPS": "CAP",
    "MKPS": "CAP",
    "WKPS": "CAP",
    # Injections
    "AMP": "INJ",
    "AMPD": "INJ",
    "AMPT": "INJ",
    "IFIJ": "INJ",
    "IFLG": "INJ",
    "IJLG": "INJ",
    "IJSU": "INJ",
    "IMP": "INJ",
    "PFLA": "INJ",
    "PSTI": "INJ",
    "DSTF": "INJ",
    "FSPN": "INJ",
    "FSPR": "INJ",
    "INST": "INJ",
    "INFT": "INJ",
    # Solutions
    "LSG": "SOL",
    "SIRP": "SOL",
    "ELXR": "SOL",
    "TRAE": "SOL",
    "SUSP": "SOL",
    "RSUSP": "SOL",
    "EMUL": "SOL",
    "EMULE": "SOL",
    "RSCHA": "SOL",
    "SCHAU": "SOL",
    # Creams
    "CREM": "CRE",
    "NCREM": "CRE",
    # Ointments
    "SALB": "OIN",
    "GEL": "OIN",
    "GELE": "OIN",
    "NGEL": "OIN",
    "PAST_OIN": "OIN",
    # Suppositories
    "SUPP": "SUP",
    # Inhalers
    "INHK": "INH",
    "INHL": "INH",
    "INHP": "INH",
    "DA": "INH",
    # Patches
    "PSTI_P": "PATCH",
    # Powders / Granules
    "PULV": "OTHER",
    "PULVE": "OTHER",
    "PLVD": "OTHER",
    "GRAN": "OTHER",
    "GRAM": "OTHER",
    "RGRAM": "OTHER",
    "RGRAN": "OTHER",
    "BTL": "OTHER",
    # Sprays
    "SPRY": "OTHER",
    "NSPR": "OTHER",
    # Topical
    "LOTI": "OTHER",
    "EXPT": "OTHER",
    # Combinations
    "KOMB": "OTHER",
    "EDAT": "OTHER",
    "EDGL": "OTHER",
    "ANSLB": "OTHER",
    "AUGG": "OTHER",
    "AUGS": "OTHER",
    "AUGT": "OTHER",
    "STIF": "OTHER",
}


def _classify_de(row: dict) -> str | None:
    """Classify DE dosage forms from DE_dosage_form abbreviation code."""
    raw = _cell_str(row, "DE_dosage_form").strip().upper()
    if not raw:
        return None
    if raw in _DE_CODE_MAP:
        return _DE_CODE_MAP[raw]
    # Partial match fallback
    for code, form in _DE_CODE_MAP.items():
        if raw.startswith(code) or code.startswith(raw):
            return form
    return "OTHER"


# ═══════════════════════════════════════════════════════════════════════════════
#  Tier 2: FR keyword extraction from FR_Dosage_Specification
# ═══════════════════════════════════════════════════════════════════════════════

# Priority-ordered keyword list for French pharmaceutical abbreviations
_FR_KEYWORD_MAP: list[tuple[str, str]] = [
    # Injections (must be before generic SOL)
    ("INJ", "INJ"),
    ("SER", "INJ"),  # seringue
    ("STYLO", "INJ"),
    ("PDRE", "INJ"),  # poudre pour injection (usually)
    ("PDR", "INJ"),  # poudre pour injection
    # Inhalers
    ("INHAL", "INH"),
    ("AEROSOL", "INH"),
    # Patches
    ("TRANSDERM", "PATCH"),
    ("DISP", "PATCH"),  # dispositif transdermique
    # Suppositories
    ("SUPPO", "SUP"),
    # Capsules (GELULE must come before GEL to avoid substring false match)
    ("GELULE", "CAP"),
    ("CAPSULE", "CAP"),
    # Creams
    ("CREME", "CRE"),
    # Ointments
    ("POMMADE", "OIN"),
    ("GEL ", "OIN"),  # trailing space to avoid matching GELULE
    # Tablets
    ("CPR", "TAB"),
    ("GASTRORESISTANT", "TAB"),
    ("GASTRORESISTANTE", "TAB"),
    # Solutions
    ("SOL", "SOL"),
    ("SIROP", "SOL"),
    ("SUSP", "SOL"),
    ("BUV", "SOL"),  # buvable (drinkable)
    ("ORALE", "SOL"),
    ("SACHET", "SOL"),
    ("GRANULES", "SOL"),
    ("COLLYRE", "SOL"),  # eye drops
    # Eye specific
    ("NASALE", "OTHER"),
    ("POCHE", "OTHER"),
]


def _classify_fr(row: dict) -> str | None:
    """Classify FR dosage forms from FR_Dosage_Specification text."""
    raw = _cell_str(row, "FR_Dosage_Specification").strip().upper()
    if not raw:
        return None
    for keyword, form in _FR_KEYWORD_MAP:
        if keyword in raw:
            return form
    return "OTHER"


# ═══════════════════════════════════════════════════════════════════════════════
#  Tier 2: IT keyword extraction from IT_Name_and_Package
# ═══════════════════════════════════════════════════════════════════════════════

_IT_KEYWORD_MAP: list[tuple[str, str]] = [
    # Injections
    ("fiala", "INJ"),
    ("fiale", "INJ"),
    ("siringa", "INJ"),
    ("siringhe", "INJ"),
    ("flaconcino", "INJ"),
    ("flaconcini", "INJ"),
    ("flacone", "INJ"),
    ("ev", "INJ"),
    ("sc ", "INJ"),
    ("im ", "INJ"),
    ("polv", "INJ"),  # polvere per iniezione
    # Inhalers
    ("inal", "INH"),
    # Patches
    ("cerott", "PATCH"),
    # Suppositories
    ("supp", "SUP"),
    # Creams
    ("crema", "CRE"),
    # Ointments
    ("ung", "OIN"),
    ("gel ", "OIN"),
    ("collirio", "OIN"),
    # Capsules
    ("cps", "CAP"),
    ("capsul", "CAP"),
    # Tablets
    ("cpr", "TAB"),
    ("compresse", "TAB"),
    ("compresso", "TAB"),
    ("rivestite", "TAB"),
    # Solutions
    ("soluz", "SOL"),
    ("sosp", "SOL"),
    ("orale", "SOL"),
    ("sciroppo", "SOL"),
    ("bust", "SOL"),
]


def _classify_it(row: dict) -> str | None:
    """Classify IT dosage forms from IT_Name_and_Package text."""
    raw = _cell_str(row, "IT_Name_and_Package").strip().lower()
    if not raw:
        return None
    # After the '*' is the package description
    parts = raw.split("*")
    text = parts[1] if len(parts) > 1 else raw
    for keyword, form in _IT_KEYWORD_MAP:
        if keyword in text:
            return form
    return "OTHER"


# ═══════════════════════════════════════════════════════════════════════════════
#  Tier 2: JP keyword extraction from original_drug_name
# ═══════════════════════════════════════════════════════════════════════════════

_JP_KEYWORD_MAP: list[tuple[str, str]] = [
    # Injections (before generic liquid)
    ("注射", "INJ"),
    ("点滴", "INJ"),
    ("バイアル", "INJ"),
    ("シリンジ", "INJ"),
    ("注", "INJ"),  # broad — 注 as suffix
    # Inhalers
    ("吸入", "INH"),
    ("エアゾール", "INH"),
    # Patches
    ("テープ", "PATCH"),
    ("パッチ", "PATCH"),
    # Suppositories
    ("坐剤", "SUP"),
    ("坐薬", "SUP"),
    # Creams
    ("クリーム", "CRE"),
    # Ointments
    ("軟膏", "OIN"),
    ("ゲル", "OIN"),
    ("ゼリー", "OIN"),
    # Eye drops (before SOL)
    ("点眼", "SOL"),
    ("点鼻", "SOL"),
    ("点耳", "SOL"),
    # Capsules
    ("カプセル", "CAP"),
    # Tablets
    ("錠", "TAB"),
    # Solutions / oral liquid
    ("シロップ", "SOL"),
    ("ドライシロップ", "SOL"),
    ("液", "SOL"),
    ("散", "OTHER"),
    ("顆粒", "OTHER"),
]


def _classify_jp(row: dict) -> str | None:
    """Classify JP dosage forms from original_drug_name."""
    raw = _cell_str(row, "original_drug_name").strip()
    if not raw:
        return None
    for keyword, form in _JP_KEYWORD_MAP:
        if keyword in raw:
            return form
    return "OTHER"


# ═══════════════════════════════════════════════════════════════════════════════
#  Tier 2: UK keyword extraction from original_drug_name
# ═══════════════════════════════════════════════════════════════════════════════

_EN_KEYWORD_MAP: list[tuple[str, str]] = [
    # Injections
    ("injection", "INJ"),
    ("infusion", "INJ"),
    ("vial", "INJ"),
    ("pre-filled", "INJ"),
    ("prefilled", "INJ"),
    ("syringe", "INJ"),
    ("ampoule", "INJ"),
    # Inhalers
    ("inhaler", "INH"),
    ("inhalation", "INH"),
    ("nebuliser", "INH"),
    ("nebulizer", "INH"),
    # Patches
    ("patch", "PATCH"),
    # Suppositories
    ("suppositories", "SUP"),
    ("suppository", "SUP"),
    ("pessary", "SUP"),
    ("pessaries", "SUP"),
    ("enema", "SUP"),
    # Creams
    ("cream", "CRE"),
    # Ointments
    ("ointment", "OIN"),
    ("gel ", "OIN"),
    # Capsules
    ("capsule", "CAP"),
    # Tablets
    ("tablet", "TAB"),
    ("lozenge", "TAB"),
    ("chewable", "TAB"),
    # Solutions
    ("solution", "SOL"),
    ("oral liquid", "SOL"),
    ("oral powder", "SOL"),
    ("suspension", "SOL"),
    ("syrup", "SOL"),
    ("drops", "SOL"),
    ("eye drop", "SOL"),
    ("elixir", "SOL"),
    ("mouthwash", "SOL"),
    ("mixture", "SOL"),
    ("emulsion", "SOL"),
    # Other
    ("powder", "OTHER"),
    ("granules", "OTHER"),
    ("spray", "OTHER"),
    ("shampoo", "OTHER"),
    ("foam", "OTHER"),
]


def _classify_uk(row: dict) -> str | None:
    """Classify UK dosage forms from original_drug_name."""
    raw = _cell_str(row, "original_drug_name").strip().lower()
    if not raw:
        return None
    for keyword, form in _EN_KEYWORD_MAP:
        if keyword in raw:
            return form
    return "OTHER"


def _classify_au(row: dict) -> str | None:
    """Classify AU dosage forms from original_drug_name (English keywords)."""
    # AU uses the same English keyword lookup as UK
    raw = _cell_str(row, "original_drug_name").strip().lower()
    if not raw:
        return None
    for keyword, form in _EN_KEYWORD_MAP:
        if keyword in raw:
            return form
    return "OTHER"


# ═══════════════════════════════════════════════════════════════════════════════
#  Tier 3: US route abbreviation inference
# ═══════════════════════════════════════════════════════════════════════════════

# US CMS data uses route abbreviations in drug names: "..., im/sc", "..., iv"
_US_ROUTE_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(?:iv|intravenous)\b", re.IGNORECASE), "INJ"),
    (re.compile(r"\b(?:im)\b", re.IGNORECASE), "INJ"),
    (re.compile(r"\b(?:sc|subcut|subcutaneous)\b", re.IGNORECASE), "INJ"),
    (re.compile(r"\binj(?:ection)?\b", re.IGNORECASE), "INJ"),
    (re.compile(r"\binfusion\b", re.IGNORECASE), "INJ"),
    (re.compile(r"\boral\b", re.IGNORECASE), "TAB"),
    (re.compile(r"\btablet\b", re.IGNORECASE), "TAB"),
    (re.compile(r"\binhala", re.IGNORECASE), "INH"),
    (re.compile(r"\bsolution\b", re.IGNORECASE), "SOL"),
    (re.compile(r"\bsuspension\b", re.IGNORECASE), "SOL"),
    (re.compile(r"\bsyrup\b", re.IGNORECASE), "SOL"),
    (re.compile(r"\bpowder\b", re.IGNORECASE), "OTHER"),
    (re.compile(r"\bvial\b", re.IGNORECASE), "INJ"),
    (re.compile(r"\bper\s+ml\b", re.IGNORECASE), "INJ"),
]


def _classify_us(row: dict) -> str | None:
    """Classify US dosage forms from route abbreviations in drug name."""
    raw = _cell_str(row, "original_drug_name").strip()
    if not raw:
        return None
    for pat, form in _US_ROUTE_PATTERNS:
        if pat.search(raw):
            return form
    return "OTHER"


# ═══════════════════════════════════════════════════════════════════════════════
#  Tier 4: KR suffix inference
# ═══════════════════════════════════════════════════════════════════════════════

_KR_SUFFIX_FORM_MAP: dict[str, str] = {
    "ATB": "TAB",
    "ATR": "TAB",
    "ATE": "TAB",
    "ATD": "TAB",
    "CTB": "TAB",
    "BIJ": "INJ",
    "BIS": "INJ",
    "CLQ": "INJ",
    "DGN": "INJ",
    "ASY": "SOL",
    "ALQ": "SOL",
    "AEL": "SOL",
    "COS": "SOL",
    "COM": "OIN",
    "CLT": "CRE",
    "CEN": "OIN",
    "CPL": "PATCH",
    "CSI": "INH",
}


def _classify_kr(row: dict) -> str | None:
    """Classify KR dosage form from HIRA ingredient-code suffixes when known."""
    code = _cell_str(row, "KR_Ingredient_Code").strip().upper()
    if len(code) >= 3:
        suffix = code[-3:]
        if suffix in _KR_SUFFIX_FORM_MAP:
            return _KR_SUFFIX_FORM_MAP[suffix]
    return "OTHER"


def _classify_us_nadac(row: dict) -> str | None:
    """Classify US NADAC rows from product name plus pricing unit hints."""
    text = (
        " ".join(
            part
            for part in (
                _cell_str(row, "original_drug_name"),
                _cell_str(row, "generic_name_us"),
            )
            if part
        )
        .strip()
        .lower()
    )
    pricing_unit = _cell_str(row, "US_pricing_unit").strip().upper()
    strength = _cell_str(row, "US_strength").strip().lower()

    if text:
        for keyword, form in _EN_KEYWORD_MAP:
            if keyword in text:
                return form
        if "vial" in text or "syringe" in text or "injection" in text:
            return "INJ"
        if "tablet" in text or " tab" in text:
            return "TAB"
        if "capsule" in text or " cap" in text:
            return "CAP"

    if pricing_unit == "ML" and ("/ml" in strength or "suspension" in text or "solution" in text):
        return "SOL"
    return "OTHER"


# ═══════════════════════════════════════════════════════════════════════════════
#  Public API
# ═══════════════════════════════════════════════════════════════════════════════

_COUNTRY_CLASSIFIERS = {
    "CN": _classify_cn,
    "TW": _classify_tw,
    "DE": _classify_de,
    "FR": _classify_fr,
    "IT": _classify_it,
    "JP": _classify_jp,
    "UK": _classify_uk,
    "AU": _classify_au,
    "US": _classify_us,
    "KR": _classify_kr,
    "US_NADAC": _classify_us_nadac,
}


def classify_dosage_form(row: dict, country: str) -> DosageFormResult:
    """Classify a single row's dosage form, route group, and liquid flag.

    Args:
        row: A dictionary representing one row from a pricing CSV.
        country: ISO country code (JP/KR/CN/TW/UK/AU/IT/FR/DE/US).

    Returns:
        DosageFormResult with Dosage_Form_Std, Route_Group, Is_Liquid.
    """
    classifier = _COUNTRY_CLASSIFIERS.get(country.upper())
    if classifier is None:
        return _OTHER

    form_std = classifier(row)
    if form_std is None or form_std not in _FORM_TO_ROUTE:
        return _OTHER

    return _build_result(form_std)
