"""
adapter_US_NADAC.py — United States (Medicaid NADAC) pricing adapter.

Price_Raw semantics:
    US_nadac_per_unit = National Average Drug Acquisition Cost.

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   The retail pharmacy's average ACQUISITION cost per pricing      ║
    ║   unit (often ML, EA, GM), surveyed monthly by CMS Medicaid.     ║
    ║   This is the upstream (wholesale-ish) cost that pharmacies       ║
    ║   pay; states use it as a benchmark for Medicaid reimbursement.   ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT the patient out-of-pocket price.                          ║
    ║   - NOT the Medicare Part B payment_limit (different channel,    ║
    ║     different drugs, HCPCS-grain instead of NDC-grain).           ║
    ║   - NOT the WAC (NADAC ≈ 0.5-0.85× of WAC after rebates).        ║
    ║                                                                   ║
    ║ Channel comparison (same drug, different rows now possible):     ║
    ║     Medicare ASP (Country='US')      ≈ 1.0× baseline            ║
    ║     Medicaid NADAC (Country='US_NADAC') ≈ 0.4-0.7× of ASP       ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: 002_US_NADAC.csv (~2.1M rows, weekly snapshots).
Spec source: US_strength (e.g. "0.75 MG/0.5 ML", "100 MG").
Pack_Size: 1.0 (NADAC is per pricing unit by definition).

Currency: USD. Pricing unit (US_pricing_unit) is mostly ML / EA / GM —
captured in the priced parquet for downstream auditing but doesn't change
the per-unit semantics for cross-channel comparison.
"""

from __future__ import annotations

__version__ = "1.0.0"

import re

from bot002.pricing.adapter_base import AdapterResult, BaseAdapter, safe_float
from bot002.pricing.common import parse_spec
from bot002.pricing.spec_parser import SpecResult

_MASS_PER_QUANTITY = re.compile(
    r"(\d+(?:\.\d+)?)\s*"
    r"(mg|g|mcg|µg|μg|ug|microg|microgram|micrograms)\s*/\s*"
    r"(\d+(?:\.\d+)?)?\s*(ml|mL|l|g|gm|gram|grams)\b",
    re.IGNORECASE,
)

_MASS_TO_MG = {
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


def _quote_unit(value: object) -> str:
    raw = str(value or "").strip().upper()
    if raw in {"", "NAN", "NONE"}:
        return "PRICING_UNIT"
    if raw in {"ML", "MILLILITER", "MILLILITRE"}:
        return "ML"
    if raw in {"GM", "G", "GRAM", "GRAMS"}:
        return "GM"
    if raw in {"EA", "EACH", "UNIT"}:
        return "EA"
    return raw


def _quantity_to_quote_units(value: float, unit: str, quote_unit: str) -> float | None:
    unit_norm = unit.lower()
    if quote_unit == "ML":
        if unit_norm == "ml":
            return value
        if unit_norm == "l":
            return value * 1000.0
    if quote_unit == "GM" and unit_norm in {"g", "gm", "gram", "grams"}:
        return value
    return None


def _active_mg_per_quote_unit(strength: str, quote_unit: str) -> float | None:
    match = _MASS_PER_QUANTITY.search(strength)
    if not match:
        return None
    active_value = safe_float(match.group(1))
    mass_unit = match.group(2).lower()
    denom_value = safe_float(match.group(3), default=1.0)
    denom_unit = match.group(4)
    if active_value is None or denom_value is None or denom_value <= 0:
        return None
    quote_denominator = _quantity_to_quote_units(denom_value, denom_unit, quote_unit)
    if quote_denominator is None or quote_denominator <= 0:
        return None
    return active_value * _MASS_TO_MG[mass_unit] / quote_denominator


class AdapterUSNADAC(BaseAdapter):
    COUNTRY = "US_NADAC"
    CURRENCY = "USD"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """NADAC per-unit Medicaid acquisition cost (USD).

        Fallback: brand-tier `US_nadac_per_unit` → generic-tier
        `US_generic_nadac_per_unit` (the latter is sometimes filled when
        the brand-tier surveys returned no data that month).
        """
        price = safe_float(row.get("US_nadac_per_unit"))
        if price is not None and price > 0:
            return (price, "US_nadac_per_unit")

        generic = safe_float(row.get("US_generic_nadac_per_unit"))
        if generic is not None and generic > 0:
            return (generic, "US_generic_nadac_per_unit")

        return (None, "US_nadac_per_unit")

    def adapt(self, row: dict) -> AdapterResult:
        result = super().adapt(row)
        if result.price_source == "US_generic_nadac_per_unit" and result.price_raw is not None:
            result.warnings.append("US_NADAC_GENERIC_TIER_FALLBACK")
        return result

    def extract_spec(self, row: dict):
        """Reuse the US strength parser — NADAC US_strength looks like
        '0.75 MG/0.5 ML' and parses identically to the ASP variant."""
        spec_str = row.get("US_strength", "") or ""
        quote_unit = self.extract_quote_unit(row)
        per_quote = _active_mg_per_quote_unit(str(spec_str), quote_unit)
        if per_quote is not None:
            return SpecResult(
                value=per_quote,
                unit="mg",
                is_liquid=quote_unit == "ML",
                method="NADACQuoteUnit",
            )
        return parse_spec(str(spec_str), country="US")

    def extract_pack_size(self, row: dict) -> float:
        """NADAC quotes per pricing unit, so pack_size = 1.0 (same convention
        as ASP). Pack-level totals are rebuilt downstream from pricing_unit
        + strength if needed."""
        return 1.0

    def extract_quote_unit(self, row: dict) -> str:
        return _quote_unit(row.get("US_pricing_unit"))

    def normalization_strategy(self, row: dict) -> str:
        quote_unit = self.extract_quote_unit(row)
        strength = str(row.get("US_strength", "") or "")
        if quote_unit in {"ML", "GM"} and _active_mg_per_quote_unit(strength, quote_unit) is None:
            return "nadac_per_pricing_unit_unresolved_content"
        return "nadac_per_pricing_unit_active_content"

    def quote_category(self, row: dict, result: AdapterResult) -> str:
        if result.normalization_strategy.endswith("_unresolved_content"):
            return "US_NADAC_UNRESOLVED"
        return f"US_NADAC_{result.quote_unit}"

    def comparable_scope(self, row: dict, result: AdapterResult) -> str:
        if result.normalization_strategy.endswith("_unresolved_content"):
            return "unresolved"
        return "us_nadac_pricing_unit_active_content"

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "Medicaid NADAC (USD/pricing-unit): Retail pharmacy acquisition "
            "cost surveyed monthly by CMS. Typically 0.4-0.7× of Medicare "
            "Part B payment_limit (ASP+6%) for the same drug — captures "
            "the rebate-heavy Medicaid channel rather than the Medicare "
            "physician-office channel."
        )

    def _get_spec_source_field(self) -> str:
        return "US_strength"
