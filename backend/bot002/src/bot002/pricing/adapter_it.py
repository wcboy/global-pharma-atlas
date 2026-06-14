"""
adapter_IT.py — Italy (AIFA Transparency List) pricing adapter.

Price_Raw semantics:
    Priority 1: IT_Ex_Factory_Price = Prezzo ex-factory (17.2% coverage)
    Priority 2: IT_Public_Price = Prezzo al Pubblico (99.1% coverage)

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   Ex-Factory: Manufacturer's selling price to wholesalers.       ║
    ║   Public: Full retail price including wholesale margin (+6.65%), ║
    ║     pharmacy margin (~26.7%), and IVA 10% (VAT for Rx drugs).   ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT the SSN (Servizio Sanitario Nazionale) net payment price.║
    ║   - NOT the price after MEA (Managed Entry Agreements) — these  ║
    ║     include payback, cost-sharing, and risk-sharing deals that   ║
    ║     are confidential. SSN actual payment ≈ 70-90% of ex-factory.║
    ║                                                                   ║
    ║ Deviation from real reimbursement:                                ║
    ║   - Ex-Factory rows (17.2%): ≈ 0.7-0.9× after MEA/payback      ║
    ║   - Public Price rows (82.8%): ≈ Public / 1.48-1.65 ≈ ex-factory║
    ║     then additional MEA discount → significantly above actual    ║
    ║                                                                   ║
    ║ IT_Price_Type tag in output: "ex_factory" or "public"            ║
    ║ Public-to-ExFactory conversion factor: × 0.606 (approximate)    ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: resolved_IT.csv
Spec source: IT_Group_Description (e.g. "LOSARTAN 50MG 28 UNITA' USO ORALE")
    → Spec: 50mg, Pack_Size: 28
Pack_Size: Extracted from IT_Group_Description (N before UNITA')

Italian numeric format: comma decimal (e.g. "60,69" = 60.69)
"""

from __future__ import annotations

__version__ = "1.0.0"

import re

from bot002.pricing.adapter_base import AdapterResult, BaseAdapter, safe_float
from bot002.pricing.common import SpecResult, parse_spec

_IT_MASS_PER_VOLUME = re.compile(
    r"(\d+(?:[,.]\d+)?)\s*"
    r"(mg|g|mcg|ug|µg|μg|microg|microgram|micrograms|mccg)\s*/\s*"
    r"(\d+(?:[,.]\d+)?)?\s*(ml|l)\b",
    re.IGNORECASE,
)
_IT_VOLUME = re.compile(r"(\d+(?:[,.]\d+)?)\s*(ml|l)\b", re.IGNORECASE)
_IT_MASS_TO_MG = {
    "mg": 1.0,
    "g": 1000.0,
    "mcg": 0.001,
    "ug": 0.001,
    "µg": 0.001,
    "μg": 0.001,
    "microg": 0.001,
    "microgram": 0.001,
    "micrograms": 0.001,
    "mccg": 0.001,
}


def _parse_italian_number(val) -> float | None:
    """Convert Italian-format number (comma decimal) to float.

    "60,69" → 60.69
    "7,90"  → 7.90
    "2.400,50" → 2400.50 (thousands dot + comma decimal)
    """
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("nan", "n/a", "-", ""):
        return None
    # Handle Italian thousands separator (dot) + decimal comma
    # Pattern: digits possibly separated by dots, then comma, then decimals
    # First remove thousands-separator dots, then replace comma with dot
    # Check if pattern matches Italian format (e.g. "2.400,50")
    if "," in s:
        # Remove dots used as thousands separators (only if comma exists for decimal)
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _extract_pack_from_group_desc(desc: str) -> float:
    """Extract pack size from IT_Group_Description.

    Format: "LOSARTAN 50MG 28 UNITA' USO ORALE"
                              ^^ pack_size

    The number immediately before UNITA' is the pack quantity.
    """
    if not desc:
        return 1.0
    # Match: number before UNITA (possibly with apostrophe/accent)
    m = re.search(r"(\d+(?:\.\d+)?)\s*UNIT", desc, re.IGNORECASE)
    if m:
        val = float(m.group(1))
        return max(val, 1.0)
    return 1.0


class AdapterIT(BaseAdapter):
    COUNTRY = "IT"
    CURRENCY = "EUR"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """Prefer IT_Ex_Factory_Price, fallback to IT_Public_Price.

        Both use Italian comma-decimal format ("60,69" = 60.69).
        """
        # Priority 1: Ex-Factory (closer to real transaction price)
        efp = _parse_italian_number(row.get("IT_Ex_Factory_Price"))
        if efp is not None and efp > 0:
            return (efp, "IT_Ex_Factory_Price")

        # Priority 2: Public Price (includes margins + IVA)
        pp = _parse_italian_number(row.get("IT_Public_Price"))
        if pp is not None and pp > 0:
            return (pp, "IT_Public_Price")

        return (None, "IT_Public_Price")

    def adapt(self, row: dict) -> AdapterResult:
        """Override to add IT_Price_Type warning tag."""
        result = super().adapt(row)
        # Tag which price tier was used
        if result.price_source == "IT_Ex_Factory_Price":
            result.warnings.append("IT_PRICE_TYPE:ex_factory")
        elif result.price_source == "IT_Public_Price" and result.price_raw is not None:
            result.warnings.append("IT_PRICE_TYPE:public")
        return result

    def extract_spec(self, row: dict):
        """Parse spec from IT_Group_Description.

        Format: "AMOXICILLINA+ACIDO CLAVULANICO 875+125MG 12 UNITA' USO ORALE"
        The spec_parser handles compound specs like "875+125MG" via PatternC.
        """
        desc = row.get("IT_Group_Description", "") or ""
        total_content = _extract_it_liquid_total_content(row)
        if total_content.value is not None:
            return total_content
        return parse_spec(str(desc), country="IT")

    def extract_pack_size(self, row: dict) -> float:
        """Extract N from "...N UNITA' USO..." in IT_Group_Description."""
        desc = row.get("IT_Group_Description", "") or ""
        return _extract_pack_from_group_desc(str(desc))

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "AIFA Transparency List price (EUR/pack): Either ex-factory "
            "(IT_Ex_Factory_Price, 17.2% of rows) or public retail price "
            "(IT_Public_Price, 82.8% of rows, includes wholesale+pharmacy "
            "margins+IVA ≈ 48-65% above ex-factory). SSN net payment after "
            "MEA/payback discounts is typically 70-90% of ex-factory."
        )

    def _get_spec_source_field(self) -> str:
        return "IT_Group_Description"


def _extract_it_liquid_total_content(row: dict) -> SpecResult:
    text = " ".join(
        str(row.get(col) or "") for col in ("IT_Group_Description", "IT_Name_and_Package")
    )
    if not text:
        return SpecResult(None, None, False, None)

    normalized = text.replace(",", ".")
    match = _IT_MASS_PER_VOLUME.search(normalized)
    if not match:
        return SpecResult(None, None, False, None)
    if _is_it_fixed_combination_concentration(normalized, match):
        return SpecResult(None, None, False, None)

    mass_value = safe_float(match.group(1))
    mass_unit = match.group(2).lower()
    denom_value = safe_float(match.group(3), default=1.0)
    denom_unit = match.group(4).lower()
    if mass_value is None or denom_value is None or denom_value <= 0:
        return SpecResult(None, None, False, None)

    denominator_ml = denom_value * (1000.0 if denom_unit == "l" else 1.0)
    container_ml = _extract_it_container_ml(normalized, match)
    if container_ml is None or container_ml <= denominator_ml:
        return SpecResult(None, None, False, None)

    total_mg = mass_value * _IT_MASS_TO_MG[mass_unit] / denominator_ml * container_ml
    return SpecResult(value=total_mg, unit="mg", is_liquid=True, method="IT_TotalContent")


def _extract_it_container_ml(text: str, concentration_match: re.Match) -> float | None:
    after = [
        _it_volume_to_ml(match)
        for match in _IT_VOLUME.finditer(text, pos=concentration_match.end())
    ]
    after = [value for value in after if value is not None and value > 0]
    if after:
        return after[0]

    before = [
        _it_volume_to_ml(match)
        for match in _IT_VOLUME.finditer(text[: concentration_match.start()])
    ]
    before = [value for value in before if value is not None and value > 0]
    return before[-1] if before else None


def _is_it_fixed_combination_concentration(text: str, concentration_match: re.Match) -> bool:
    prefix = text[max(0, concentration_match.start() - 24) : concentration_match.start()]
    if re.search(r"\d\s*\+\s*$", prefix):
        return True
    product_span = text[: concentration_match.start()]
    return "+" in product_span and re.search(r"\d\s*\+\s*\d", product_span) is not None


def _it_volume_to_ml(match: re.Match) -> float | None:
    value = safe_float(match.group(1))
    if value is None:
        return None
    return value * (1000.0 if match.group(2).lower() == "l" else 1.0)
