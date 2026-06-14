"""
adapter_CN.py — China (NMPRD centralized procurement) pricing adapter.

Price_Raw semantics:
    Primary:  CN_unit_comparable_price = 单品价 (per-unit comparable price).
    Fallback: CN_listing_price = 挂网价 (listing price on the provincial
              centralized procurement platform).

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   Centralized procurement listing price — the official per-unit  ║
    ║   price at which drugs are listed on provincial bidding           ║
    ║   platforms. For 集采 (VBP) products, this = winning bid price.  ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT the retail pharmacy price (pharmacies may add ≤15%       ║
    ║     markup for non-hospital sales).                               ║
    ║   - NOT the hospital selling price (zero-markup policy since      ║
    ║     2017 means hospital price = procurement price for public      ║
    ║     hospitals, but private facilities may differ).                 ║
    ║                                                                   ║
    ║ Deviation from real reimbursement: ≈ 1.0×                         ║
    ║   - VBP (集采) generic drugs: 1.0× (bidding price = payment)     ║
    ║   - National negotiated (国谈) innovators: 1.0×                  ║
    ║   - Non-VBP generics: 0.85-1.0× (actual may be below listing)   ║
    ║   - OTC / non-reimbursed: NOT in this database                   ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: resolved_CN.csv
Pack_Size: Always 1.0 (per single dosage unit)

Special notes:
    - CN_strength field contains Chinese-format specs (e.g. "0.25g", "每片0.1g")
    - ~47% of CN drugs are 中成药 (TCM) tagged as TCM_UNMAPPED in resolver
    - CN data uses lowercase column convention (country vs Country)
"""

from __future__ import annotations

__version__ = "1.0.0"

import re

from bot002.pricing.adapter_base import AdapterResult, BaseAdapter, safe_float
from bot002.pricing.common import SpecResult, parse_spec

_CN_MASS = r"(\d+(?:\.\d+)?|\.\d+)\s*(kg|g|mg|mcg|ug|µg|μg|微克|毫克|克)"
_CN_COLON_ACTIVE = re.compile(rf"{_CN_MASS}\s*[:：]\s*{_CN_MASS}", re.IGNORECASE)
_CN_MASS_PER_BASE = re.compile(
    rf"{_CN_MASS}\s*/\s*(\d+(?:\.\d+)?|\.\d+)?\s*(g|ml|克|毫升)",
    re.IGNORECASE,
)
_CN_CONTAINER_PER_BASE = re.compile(
    rf"(\d+(?:\.\d+)?|\.\d+)\s*(g|克|ml|毫升)\s*[\(（]?\s*"
    rf"(?:(\d+(?:\.\d+)?|\.\d+)\s*(g|克|ml|毫升)\s*[:：]\s*)"
    rf"{_CN_MASS}",
    re.IGNORECASE,
)
_CN_PERCENT_CONTAINER = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*%\s*(?:[\(（,，;；]\s*)?"
    r"(?:每(?:瓶|支|盒|袋|罐)\s*)?"
    r"(\d+(?:\.\d+)?|\.\d+)\s*(g|克|ml|毫升)",
    re.IGNORECASE,
)
_CN_CONTAINER_PERCENT = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*(g|克|ml|毫升)\s*(?:/|／)?\s*(?:支|瓶|盒|袋|罐)?"
    r"\s*[\(（]\s*(\d+(?:\.\d+)?|\.\d+)\s*%[^）\)]*[\)）]",
    re.IGNORECASE,
)
_CN_CONTAINER_ONLY = re.compile(
    r"^\s*(?:复方\s*)?[\(（]?\s*(?:每(?:瓶|支|盒|袋|罐)\s*)?"
    r"(\d+(?:\.\d+)?|\.\d+)\s*(g|克|ml|毫升)\s*[\)）]?"
    r"(?:\s*(?:/|／)\s*(?:支|瓶|盒|袋|罐))*\s*$",
    re.IGNORECASE,
)
_CN_PERCENT_ONLY = re.compile(r"^\s*(\d+(?:\.\d+)?|\.\d+)\s*%\s*$", re.IGNORECASE)
_CN_METERED_DOSE = re.compile(
    rf"{_CN_MASS}\s*/\s*(?:喷|噴|揿|撳|吸)[^,，;；]*[,，;；]\s*"
    r"(\d+(?:\.\d+)?|\.\d+)\s*(?:喷|噴|揿|撳|吸)\s*/?\s*(?:支|瓶|盒)?",
    re.IGNORECASE,
)
_CN_METERED_DOSE_REVERSED = re.compile(
    r"(?:每瓶|每支|每罐|每盒)?\s*(\d+(?:\.\d+)?|\.\d+)\s*(?:喷|噴|揿|撳|吸).*?"
    rf"(?:每(?:喷|噴|揿|撳|吸)|含).*?{_CN_MASS}",
    re.IGNORECASE,
)
_CN_METERED_DOSE_PER_ACTUATION = re.compile(rf"{_CN_MASS}\s*/\s*(?:喷|噴|揿|撳|吸)", re.IGNORECASE)
_CN_CHEM_FORMULA_BEFORE_MASS = re.compile(
    r"C\d+H\d+(?:[A-Z][a-z]?\d*)*(?=(?:\d*\.\d+|\.\d+)\s*(?:kg|g|mg|mcg|ug|µg|μg|微克|毫克|克))"
)
_CN_FORM_WORDS_RE = re.compile(
    r"复方|片|胶囊|膠囊|注射液|注射剂|注射劑|乳膏|软膏|軟膏|洗剂|洗劑|"
    r"凝胶|凝膠|滴眼液|滴鼻液|溶液|混悬液|混懸液|气雾剂|氣霧劑|喷雾剂|噴霧劑"
)
_CN_MASS_TO_MG = {
    "kg": 1_000_000.0,
    "g": 1000.0,
    "克": 1000.0,
    "mg": 1.0,
    "毫克": 1.0,
    "mcg": 0.001,
    "ug": 0.001,
    "µg": 0.001,
    "μg": 0.001,
    "微克": 0.001,
}
_CN_BASE_TO_SIZE = {
    "g": 1.0,
    "克": 1.0,
    "ml": 1.0,
    "毫升": 1.0,
}


class AdapterCN(BaseAdapter):
    COUNTRY = "CN"
    CURRENCY = "CNY"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """Try CN_unit_comparable_price first, fallback to CN_listing_price.

        unit_comparable_price is the standardized per-unit price.
        listing_price is the VBP-platform listing price (挂网价).
        """
        # Primary: per-unit comparable price
        price = safe_float(row.get("CN_unit_comparable_price"))
        if price is not None and price > 0:
            listing_price = safe_float(row.get("CN_listing_price"))
            conversion_ratio = safe_float(row.get("CN_conversion_ratio"))
            if _is_cn_ratio_divided_unit_price_suspicious(
                row, price, listing_price, conversion_ratio
            ):
                return (listing_price, "CN_listing_price_ratio_guard")
            return (price, "CN_unit_comparable_price")

        # Fallback: listing price
        price = safe_float(row.get("CN_listing_price"))
        if price is not None and price > 0:
            return (price, "CN_listing_price")

        return (None, "CN_unit_comparable_price")

    def extract_spec(self, row: dict):
        """Parse CN_strength through spec_parser with CN hooks (Chinese units)."""
        spec_str = _normalize_cn_strength_text(str(row.get("CN_strength", "") or ""))
        self._last_scope_hint = ""

        metered = _extract_cn_metered_dose(spec_str)
        if metered.value is not None:
            self._last_scope_hint = "metered_dose"
            return metered
        if _is_cn_metered_dose_without_count(spec_str, row):
            self._last_scope_hint = "metered_dose_unresolved"
            return SpecResult(None, None, False, None)

        named_active = _extract_cn_named_active_content(spec_str, row)
        if named_active.value is not None:
            self._last_scope_hint = "topical" if _is_cn_topical_form(row) else "named_active"
            return named_active

        topical = _extract_cn_topical_content(spec_str, row)
        if topical.value is not None:
            self._last_scope_hint = "topical"
            return topical
        if _is_cn_topical_form(row) and _is_cn_topical_percent_without_container(spec_str):
            self._last_scope_hint = "topical_percent_unresolved"
            return SpecResult(None, None, False, None)
        if _is_cn_topical_form(row) and _is_cn_container_only(spec_str):
            self._last_scope_hint = "topical_container_only"
            return SpecResult(None, None, False, None)

        liquid_percent = _extract_cn_liquid_percent_container(spec_str, row)
        if liquid_percent.value is not None:
            self._last_scope_hint = (
                "oral_liquid_percent" if _is_cn_oral_liquid_form(row) else "external_liquid_percent"
            )
            return liquid_percent
        liquid_container_hint = _cn_liquid_container_only_hint(spec_str, row)
        if liquid_container_hint:
            self._last_scope_hint = liquid_container_hint
            return SpecResult(None, None, False, None)

        total_content = _extract_cn_total_content(spec_str)
        if total_content.value is not None:
            return total_content
        return parse_spec(spec_str, country="CN")

    def extract_pack_size(self, row: dict) -> float:
        """CN prices are per-unit. Pack_Size is always 1.0."""
        return 1.0

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "Centralized procurement listing price (挂网价/集采中标价): "
            "Per-unit price on provincial VBP platforms. For VBP drugs, "
            "this equals the insurance payment standard (零差率 zero-markup). "
            "Non-VBP drugs may have 5-15% actual discounts below listing."
        )

    def _get_spec_source_field(self) -> str:
        return "CN_strength"

    def normalization_strategy(self, row: dict) -> str:
        hint = getattr(self, "_last_scope_hint", "")
        if hint == "topical_container_only":
            return "cn_topical_unresolved_content"
        if hint == "topical_percent_unresolved":
            return "cn_topical_percent_unresolved_content"
        if hint == "topical":
            return "cn_topical_active_content"
        if hint == "metered_dose":
            return "cn_metered_dose_container_active_content"
        if hint == "metered_dose_unresolved":
            return "cn_metered_dose_unresolved_content"
        if hint == "oral_liquid_percent":
            return "cn_oral_liquid_percent_container_active_content"
        if hint == "external_liquid_percent":
            return "cn_external_liquid_percent_container_active_content"
        if hint == "named_active":
            return "cn_named_active_content"
        if hint == "inhalation_container_only":
            return "cn_inhalation_unresolved_content"
        if hint == "oral_liquid_container_only":
            return "cn_oral_liquid_unresolved_content"
        if hint == "external_liquid_container_only":
            return "cn_external_liquid_unresolved_content"
        return super().normalization_strategy(row)

    def quote_category(self, row: dict, result: AdapterResult) -> str:
        hint = getattr(self, "_last_scope_hint", "")
        if hint == "topical_container_only":
            return "CN_TOPICAL_CONTAINER_ONLY_UNRESOLVED"
        if hint == "topical_percent_unresolved":
            return "CN_TOPICAL_PERCENT_CONTAINER_UNRESOLVED"
        if hint == "topical":
            return "CN_TOPICAL_ACTIVE_CONTENT"
        if hint == "metered_dose":
            return "CN_METERED_DOSE_CONTAINER"
        if hint == "metered_dose_unresolved":
            return "CN_METERED_DOSE_COUNT_UNRESOLVED"
        if hint == "oral_liquid_percent":
            return "CN_ORAL_LIQUID_PERCENT_CONTAINER"
        if hint == "external_liquid_percent":
            return "CN_EXTERNAL_LIQUID_PERCENT_CONTAINER"
        if hint == "named_active":
            return "CN_NAMED_ACTIVE_CONTENT"
        if hint == "inhalation_container_only":
            return "CN_INHALATION_CONTAINER_ONLY_UNRESOLVED"
        if hint == "oral_liquid_container_only":
            return "CN_ORAL_LIQUID_CONTAINER_ONLY_UNRESOLVED"
        if hint == "external_liquid_container_only":
            return "CN_EXTERNAL_LIQUID_CONTAINER_ONLY_UNRESOLVED"
        return super().quote_category(row, result)

    def comparable_scope(self, row: dict, result: AdapterResult) -> str:
        hint = getattr(self, "_last_scope_hint", "")
        if hint == "topical_container_only":
            return "unresolved"
        if hint == "topical_percent_unresolved":
            return "unresolved"
        if hint == "topical":
            return "cn_topical_active_content_mg"
        if hint == "metered_dose":
            return "cn_metered_dose_active_content_mg"
        if hint == "metered_dose_unresolved":
            return "unresolved"
        if hint == "oral_liquid_percent":
            return "cn_oral_liquid_active_content_mg"
        if hint == "external_liquid_percent":
            return "cn_external_liquid_active_content_mg"
        if hint == "named_active":
            return "cn_named_active_content_mg"
        if hint in {
            "inhalation_container_only",
            "oral_liquid_container_only",
            "external_liquid_container_only",
        }:
            return "unresolved"
        return super().comparable_scope(row, result)

    def pricing_evidence(self, row: dict, result: AdapterResult) -> str:
        return f"{super().pricing_evidence(row, result)};cn_strength={str(row.get('CN_strength') or '').strip()}"


def _normalize_cn_strength_text(spec: str) -> str:
    return _CN_CHEM_FORMULA_BEFORE_MASS.sub("", spec or "")


def _is_cn_ratio_divided_unit_price_suspicious(
    row: dict,
    unit_price: float | None,
    listing_price: float | None,
    conversion_ratio: float | None,
) -> bool:
    if (
        unit_price is None
        or listing_price is None
        or conversion_ratio is None
        or unit_price <= 0
        or listing_price <= 0
        or conversion_ratio < 100
        or unit_price >= 0.001
        or not _is_cn_oral_solid_form(row)
    ):
        return False
    expected = listing_price / conversion_ratio
    return expected > 0 and abs(expected - unit_price) / unit_price < 0.01


def _extract_cn_named_active_content(spec: str, row: dict) -> SpecResult:
    if not spec:
        return SpecResult(None, None, False, None)
    candidates = _cn_active_name_candidates(row)
    if not candidates:
        return SpecResult(None, None, False, None)
    for candidate in candidates:
        match = re.search(rf"{re.escape(candidate)}\s*{_CN_MASS}", spec, re.IGNORECASE)
        if not match:
            continue
        active_value = safe_float(match.group(1))
        active_unit = match.group(2).lower()
        if active_value is None:
            continue
        active_mg = active_value * _CN_MASS_TO_MG[active_unit]
        multiplier = _cn_named_active_container_multiplier(spec, match.start())
        return SpecResult(
            value=active_mg * multiplier,
            unit="mg",
            is_liquid=False,
            method="CN_NamedActiveContent",
        )
    return SpecResult(None, None, False, None)


def _cn_active_name_candidates(row: dict) -> list[str]:
    names = [
        str(row.get("generic_name_cn") or ""),
        str(row.get("original_drug_name") or ""),
    ]
    candidates: list[str] = []
    for name in names:
        clean = _CN_FORM_WORDS_RE.sub("", name).strip()
        for token in (clean, name.replace("复方", "").strip()):
            token = _CN_FORM_WORDS_RE.sub("", token).strip()
            if len(token) >= 2 and token not in candidates:
                candidates.append(token)
    return candidates


def _cn_named_active_container_multiplier(spec: str, active_start: int) -> float:
    prefix = spec[:active_start]
    per_base = re.search(
        r"每\s*(\d+(?:\.\d+)?|\.\d+)?\s*(g|克|ml|毫升)", prefix[-20:], re.IGNORECASE
    )
    if not per_base:
        return 1.0
    base_value = safe_float(per_base.group(1), default=1.0)
    base_unit = per_base.group(2).lower()
    container = re.search(r"(\d+(?:\.\d+)?|\.\d+)\s*(g|克|ml|毫升)", spec, re.IGNORECASE)
    if base_value is None or base_value <= 0 or not container:
        return 1.0
    container_value = safe_float(container.group(1))
    container_unit = container.group(2).lower()
    if container_value is None or _cn_base_dimension(container_unit) != _cn_base_dimension(
        base_unit
    ):
        return 1.0
    return (container_value * _CN_BASE_TO_SIZE[container_unit]) / (
        base_value * _CN_BASE_TO_SIZE[base_unit]
    )


def _cn_base_dimension(unit: str) -> str:
    return "volume" if unit in {"ml", "毫升"} else "mass"


def _extract_cn_liquid_percent_container(spec: str, row: dict) -> SpecResult:
    if not (_is_cn_oral_liquid_form(row) or _is_cn_external_liquid_form(row)):
        return SpecResult(None, None, False, None)
    percent_match = _CN_PERCENT_CONTAINER.search(spec)
    if not percent_match:
        return SpecResult(None, None, False, None)
    percent = safe_float(percent_match.group(1))
    container_value = safe_float(percent_match.group(2))
    container_unit = percent_match.group(3).lower()
    if percent is None or container_value is None:
        return SpecResult(None, None, False, None)
    container_size = container_value * _CN_BASE_TO_SIZE[container_unit]
    return SpecResult(
        value=percent * 10.0 * container_size,
        unit="mg",
        is_liquid=container_unit in {"ml", "毫升"},
        method="CN_PercentContainerTotalContent",
    )


def _extract_cn_total_content(spec: str) -> SpecResult:
    if not spec:
        return SpecResult(None, None, False, None)

    colon_match = _CN_COLON_ACTIVE.search(spec)
    if colon_match:
        active_value = safe_float(colon_match.group(3))
        active_unit = colon_match.group(4).lower()
        if active_value is not None:
            return SpecResult(
                value=active_value * _CN_MASS_TO_MG[active_unit],
                unit="mg",
                is_liquid=False,
                method="CN_ContainerActive",
            )

    concentration_match = _CN_MASS_PER_BASE.search(spec)
    if not concentration_match:
        return SpecResult(None, None, False, None)

    active_value = safe_float(concentration_match.group(1))
    active_unit = concentration_match.group(2).lower()
    denom_value = safe_float(concentration_match.group(3), default=1.0)
    denom_unit = concentration_match.group(4).lower()
    if active_value is None or denom_value is None or denom_value <= 0:
        return SpecResult(None, None, False, None)

    package_size = _extract_cn_package_size(spec, start=concentration_match.end(), unit=denom_unit)
    if package_size is None:
        return SpecResult(None, None, False, None)

    active_mg = active_value * _CN_MASS_TO_MG[active_unit]
    active_per_base = active_mg / (denom_value * _CN_BASE_TO_SIZE[denom_unit])
    return SpecResult(
        value=active_per_base * package_size,
        unit="mg",
        is_liquid=denom_unit in {"ml", "毫升"},
        method="CN_TotalContent",
    )


def _extract_cn_package_size(spec: str, *, start: int, unit: str) -> float | None:
    pattern = re.compile(rf"(\d+(?:\.\d+)?|\.\d+)\s*{re.escape(unit)}", re.IGNORECASE)
    matches = [safe_float(match.group(1)) for match in pattern.finditer(spec, pos=start)]
    matches = [value for value in matches if value is not None and value > 0]
    return matches[-1] if matches else None


def _is_cn_topical_form(row: dict) -> bool:
    text = str(row.get("CN_dosage_form") or "")
    return bool(re.search(r"乳膏|软膏|軟膏|凝胶|凝膠|搽剂|搽劑|外用", text))


def _is_cn_oral_liquid_form(row: dict) -> bool:
    text = str(row.get("CN_dosage_form") or "")
    return bool(re.search(r"口服.*(?:液|剂|劑)|混悬|混懸|糖浆|糖漿", text))


def _is_cn_external_liquid_form(row: dict) -> bool:
    text = str(row.get("CN_dosage_form") or "")
    return bool(re.search(r"洗剂|洗劑|搽剂|搽劑|外用.*(?:液|剂|劑)", text))


def _is_cn_inhalation_form(row: dict) -> bool:
    text = str(row.get("CN_dosage_form") or "")
    return bool(re.search(r"吸入|气雾|氣霧|喷雾|噴霧|雾化|霧化", text))


def _is_cn_oral_solid_form(row: dict) -> bool:
    text = str(row.get("CN_dosage_form") or "")
    return bool(re.search(r"片|胶囊|膠囊|丸|颗粒|顆粒", text))


def _extract_cn_topical_content(spec: str, row: dict) -> SpecResult:
    if not _is_cn_topical_form(row):
        return SpecResult(None, None, False, None)

    container_match = _CN_CONTAINER_PER_BASE.search(spec)
    if container_match:
        container_value = safe_float(container_match.group(1))
        container_unit = container_match.group(2).lower()
        base_value = safe_float(container_match.group(3), default=1.0)
        base_unit = (container_match.group(4) or container_unit).lower()
        active_value = safe_float(container_match.group(5))
        active_unit = container_match.group(6).lower()
        if (
            container_value is not None
            and base_value is not None
            and base_value > 0
            and active_value is not None
        ):
            container_size = container_value * _CN_BASE_TO_SIZE[container_unit]
            base_size = base_value * _CN_BASE_TO_SIZE[base_unit]
            active_mg = active_value * _CN_MASS_TO_MG[active_unit]
            return SpecResult(
                value=active_mg / base_size * container_size,
                unit="mg",
                is_liquid=False,
                method="CN_TopicalTotalContent",
            )

    percent_match = _CN_PERCENT_CONTAINER.search(spec)
    if percent_match:
        percent = safe_float(percent_match.group(1))
        container_value = safe_float(percent_match.group(2))
        container_unit = percent_match.group(3).lower()
        if percent is not None and container_value is not None:
            # w/w or w/v percentage: 1% = 10 mg/g or 10 mg/ml.
            container_size = container_value * _CN_BASE_TO_SIZE[container_unit]
            return SpecResult(
                value=percent * 10.0 * container_size,
                unit="mg",
                is_liquid=container_unit in {"ml", "毫升"},
                method="CN_TopicalPercentTotalContent",
            )

    container_percent_match = _CN_CONTAINER_PERCENT.search(spec)
    if container_percent_match:
        container_value = safe_float(container_percent_match.group(1))
        container_unit = container_percent_match.group(2).lower()
        percent = safe_float(container_percent_match.group(3))
        if percent is not None and container_value is not None:
            container_size = container_value * _CN_BASE_TO_SIZE[container_unit]
            return SpecResult(
                value=percent * 10.0 * container_size,
                unit="mg",
                is_liquid=container_unit in {"ml", "毫升"},
                method="CN_TopicalPercentTotalContent",
            )

    return SpecResult(None, None, False, None)


def _is_cn_container_only(spec: str) -> bool:
    return _CN_CONTAINER_ONLY.match(spec or "") is not None


def _is_cn_topical_percent_without_container(spec: str) -> bool:
    return _CN_PERCENT_ONLY.match(spec or "") is not None


def _cn_liquid_container_only_hint(spec: str, row: dict) -> str:
    if not _is_cn_container_only(spec):
        return ""
    if _is_cn_inhalation_form(row):
        return "inhalation_container_only"
    if _is_cn_oral_liquid_form(row):
        return "oral_liquid_container_only"
    if _is_cn_external_liquid_form(row):
        return "external_liquid_container_only"
    return ""


def _is_cn_metered_dose_without_count(spec: str, row: dict) -> bool:
    if not _CN_METERED_DOSE_PER_ACTUATION.search(spec or ""):
        return False
    if _extract_cn_metered_dose(spec).value is not None:
        return False
    form = str(row.get("CN_dosage_form") or "")
    return bool(re.search(r"气雾|氣霧|喷雾|噴霧|吸入", form))


def _extract_cn_metered_dose(spec: str) -> SpecResult:
    match = _CN_METERED_DOSE.search(spec)
    if match:
        active_value = safe_float(match.group(1))
        active_unit = match.group(2).lower()
        dose_count = safe_float(match.group(3))
        if active_value is not None and dose_count is not None and dose_count > 0:
            return SpecResult(
                value=active_value * _CN_MASS_TO_MG[active_unit] * dose_count,
                unit="mg",
                is_liquid=True,
                method="CN_MeteredDoseTotalContent",
            )

    reversed_match = _CN_METERED_DOSE_REVERSED.search(spec)
    if reversed_match:
        dose_count = safe_float(reversed_match.group(1))
        active_value = safe_float(reversed_match.group(2))
        active_unit = reversed_match.group(3).lower()
        if active_value is not None and dose_count is not None and dose_count > 0:
            return SpecResult(
                value=active_value * _CN_MASS_TO_MG[active_unit] * dose_count,
                unit="mg",
                is_liquid=True,
                method="CN_MeteredDoseTotalContent",
            )

    return SpecResult(None, None, False, None)
