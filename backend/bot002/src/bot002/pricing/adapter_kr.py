"""
adapter_KR.py — South Korea (HIRA weighted average) pricing adapter.

Price_Raw semantics:
    KR_Weighted_Average_Price = 건강보험 가중평균가 (Health Insurance
    Weighted Average Price), set by HIRA (Health Insurance Review
    and Assessment Service).

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   Weighted average of HIRA-approved prices across all            ║
    ║   manufacturers of the same ingredient+spec. Per single unit     ║
    ║   (tablet/capsule/vial).                                         ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT a manufacturer-specific price (it's a weighted average).  ║
    ║   - NOT the actual net price for innovative drugs under RSA       ║
    ║     (Risk Sharing Agreement) — RSA discounts are confidential.    ║
    ║   - NOT the patient copayment (typically 30-50% of this price).   ║
    ║                                                                   ║
    ║ Deviation from real reimbursement: ≈ 0.95-1.05×                   ║
    ║   - Generic drugs:     ≈ 1.0× (competitive, transparent)         ║
    ║   - Innovative (RSA):  1.1-1.3× (confidential RSA discounts)     ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: resolved_KR.csv
Pack_Size: Always 1.0 (HIRA price is per ingredient-spec unit)
"""

from __future__ import annotations

__version__ = "1.0.0"

import re

from bot002.pricing.adapter_base import AdapterResult, BaseAdapter, safe_float
from bot002.pricing.common import SpecResult, parse_spec

_KR_LEADING_TOTAL_SPEC = re.compile(
    r"^\s*(\d+(?:\.\d+)?|\.\d+)\s*" r"(mg|g|mcg|ug|µg|μg|microg|microgram|micrograms)\s*\(",
    re.IGNORECASE,
)
_KR_CONCENTRATION_SPEC = re.compile(
    r"^\s*(\d+(?:\.\d+)?|\.\d+)\s*"
    r"(mg|g|mcg|ug|µg|μg|microg|microgram|micrograms)\s*"
    r"\(\s*(\d+(?:\.\d+)?|\.\d+)\s*"
    r"(mg|g|mcg|ug|µg|μg|microg|microgram|micrograms)\s*/\s*"
    r"(\d+(?:\.\d+)?|\.\d+)?\s*mL\s*\)",
    re.IGNORECASE,
)
_KR_PRICE_PER_ML_SUFFIXES = {"ASY", "ALQ", "AEL"}
_KR_MASS_TO_MG = {
    "mg": 1.0,
    "g": 1000.0,
    "mcg": 0.001,
    "ug": 0.001,
    "µg": 0.001,
    "μg": 0.001,
    "microg": 0.001,
    "microgram": 0.001,
    "micrograms": 0.001,
}


class AdapterKR(BaseAdapter):
    COUNTRY = "KR"
    CURRENCY = "KRW"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """KR_Weighted_Average_Price: per-unit HIRA weighted average (KRW)."""
        price = safe_float(row.get("KR_Weighted_Average_Price"))
        return (price, "KR_Weighted_Average_Price")

    def extract_spec(self, row: dict):
        """Parse KR_Ingredient_Spec through spec_parser with KR hooks."""
        self._last_spec_source = "KR_Ingredient_Spec"
        spec_str = row.get("KR_Ingredient_Spec", "") or ""
        concentration = _extract_kr_price_per_ml_concentration(row)
        if concentration.value is not None:
            self._last_spec_source = "KR_Ingredient_Spec_Concentration"
            return concentration
        leading_total = _extract_kr_leading_total(str(spec_str))
        if leading_total:
            return parse_spec(leading_total, country="KR")
        return parse_spec(str(spec_str), country="KR")

    def extract_pack_size(self, row: dict) -> float:
        """HIRA price = per ingredient-spec unit. Pack_Size is always 1.0."""
        return 1.0

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "HIRA Weighted Average Price (가중평균가): Insurance-approved weighted "
            "average price per single dosage unit across all manufacturers. "
            "Innovative drugs under RSA may have 10-30% confidential discounts "
            "not reflected here."
        )

    def _get_spec_source_field(self) -> str:
        return getattr(self, "_last_spec_source", "KR_Ingredient_Spec")

    def extract_quote_unit(self, row: dict) -> str:
        if _is_kr_price_per_ml_concentration_row(row):
            return "ML"
        return "pack"

    def normalization_strategy(self, row: dict) -> str:
        if _is_kr_price_per_ml_concentration_row(row):
            return "kr_price_per_ml_active_concentration"
        return "price_per_active_content"

    def quote_category(self, row: dict, result: AdapterResult) -> str:
        suffix = _kr_code_suffix(row)
        if _is_kr_price_per_ml_concentration_row(row):
            return f"KR_{suffix}_PRICE_PER_ML"
        if suffix:
            return f"KR_{suffix}_FORM_QUOTE"
        return super().quote_category(row, result)

    def comparable_scope(self, row: dict, result: AdapterResult) -> str:
        suffix = _kr_code_suffix(row)
        if _is_kr_price_per_ml_concentration_row(row):
            return f"kr_{suffix.lower()}_active_concentration"
        if suffix:
            return f"kr_{suffix.lower()}_active_content"
        return super().comparable_scope(row, result)

    def pricing_evidence(self, row: dict, result: AdapterResult) -> str:
        suffix = _kr_code_suffix(row)
        base = super().pricing_evidence(row, result)
        code = str(row.get("KR_Ingredient_Code") or "").strip().upper()
        return f"{base};ingredient_code={code};suffix={suffix}"


def _extract_kr_leading_total(spec: str) -> str | None:
    match = _KR_LEADING_TOTAL_SPEC.search(spec)
    if not match:
        return None
    return f"{match.group(1)}{match.group(2)}"


def _extract_kr_price_per_ml_concentration(row: dict) -> SpecResult:
    if not _is_kr_price_per_ml_concentration_row(row):
        return SpecResult(None, None, False, None)

    spec = str(row.get("KR_Ingredient_Spec") or "")
    match = _KR_CONCENTRATION_SPEC.search(spec)
    if not match:
        return SpecResult(None, None, False, None)

    concentration_value = safe_float(match.group(3))
    concentration_unit = match.group(4).lower()
    denominator_value = safe_float(match.group(5), default=1.0)
    if (
        concentration_value is None
        or denominator_value is None
        or denominator_value <= 0
        or concentration_unit not in _KR_MASS_TO_MG
    ):
        return SpecResult(None, None, False, None)

    mg_per_ml = concentration_value * _KR_MASS_TO_MG[concentration_unit] / denominator_value
    if mg_per_ml <= 0:
        return SpecResult(None, None, False, None)
    return SpecResult(value=mg_per_ml, unit="mg", is_liquid=True, method="KR_PricePerMl")


def _is_kr_price_per_ml_concentration_row(row: dict) -> bool:
    code = str(row.get("KR_Ingredient_Code") or "").strip().upper()
    if len(code) < 3 or code[-3:] not in _KR_PRICE_PER_ML_SUFFIXES:
        return False
    return _KR_CONCENTRATION_SPEC.search(str(row.get("KR_Ingredient_Spec") or "")) is not None


def _kr_code_suffix(row: dict) -> str:
    code = str(row.get("KR_Ingredient_Code") or "").strip().upper()
    if len(code) < 3:
        return ""
    suffix = code[-3:]
    return suffix if suffix.isalpha() else ""
