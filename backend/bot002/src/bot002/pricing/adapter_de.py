"""
adapter_DE.py — Germany (GKV Festbetrag / Pharmacy Sales Price) pricing adapter.

Price_Raw semantics:
    Priority 1: DE_fixed_amount = Festbetrag (fixed reimbursement ceiling
                per pack, set by GKV-Spitzenverband reference pricing).
    Priority 2: DE_pharmacy_sales_price = Apothekenverkaufspreis (AVP,
                pharmacy retail price including 19% VAT).

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   Festbetrag: Maximum amount GKV (statutory health insurance)    ║
    ║     will reimburse for a given reference group. If pharmacy      ║
    ║     price > Festbetrag, patient pays the difference.             ║
    ║   AVP (fallback): Retail pharmacy selling price incl. 19% VAT.  ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT the ex-factory price (Herstellerabgabepreis, HAP).       ║
    ║   - NOT the AMNOG-negotiated price for innovative drugs (these   ║
    ║     are confidential since 2011).                                ║
    ║   - NOT the actual GKV expenditure (GKV Krankenkassen negotiate  ║
    ║     additional individual rebates under §130a SGB V).            ║
    ║                                                                   ║
    ║ Deviation from real reimbursement:                                ║
    ║   - Festbetrag drugs: ≈ 1.0× (manufacturers price AT Festbetrag)║
    ║   - AMNOG drugs (fixed_amount=0): NO Festbetrag — price is the   ║
    ║     confidential AMNOG-negotiated price (NOT in public data).    ║
    ║     Data shows 0% of rows have fixed_amount=0 (not present).    ║
    ║   - AVP includes wholesale margin (3.15% + €0.73) + pharmacy    ║
    ║     margin (3% + €8.35) + 19% VAT.                              ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: resolved_DE.csv
Spec: Derived from original_drug_name via spec_parser (primary), or
      DE_total_content / DE_pack_size (secondary, mg-level only)
Pack_Size: DE_pack_size (numeric, e.g. 30, 100)
"""

from __future__ import annotations

__version__ = "1.0.0"

import re

from bot002.pricing.adapter_base import AdapterResult, BaseAdapter, safe_float
from bot002.pricing.common import SpecResult, parse_spec

_DE_MICROGRAM = re.compile(r"(\d+(?:[,.]\d+)?)\s*(?:UG|MCG|µG|μG)(?![A-Z])", re.IGNORECASE)
_DE_FILGRASTIM_BRANDS = re.compile(
    r"\b(?:FILGRASTIM|NEUPOGEN|ZARZIO|ACCOFIL|NIVESTIM|RATIOGRASTIM|TEVAGRASTIM)\b",
    re.IGNORECASE,
)


class AdapterDE(BaseAdapter):
    COUNTRY = "DE"
    CURRENCY = "EUR"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """Prefer DE_fixed_amount (Festbetrag), fallback to DE_pharmacy_sales_price.

        Both are per-pack prices in EUR.
        """
        # Priority 1: Festbetrag (reference price ceiling)
        fa = safe_float(row.get("DE_fixed_amount"))
        if fa is not None and fa > 0:
            return (fa, "DE_fixed_amount")

        # Priority 2: AVP (pharmacy retail price)
        psp = safe_float(row.get("DE_pharmacy_sales_price"))
        if psp is not None and psp > 0:
            return (psp, "DE_pharmacy_sales_price")

        return (None, "DE_fixed_amount")

    def adapt(self, row: dict) -> AdapterResult:
        """Override to tag which price tier is used."""
        result = super().adapt(row)
        if result.price_source == "DE_fixed_amount":
            result.warnings.append("DE_PRICE_TYPE:festbetrag")
        elif result.price_source == "DE_pharmacy_sales_price":
            result.warnings.append("DE_PRICE_TYPE:avp")
        return result

    def extract_spec(self, row: dict):
        """Parse spec from original_drug_name (primary) or compute from
        DE_total_content / DE_pack_size (secondary).

        DE drug names embed specs: "5 FU MEDAC 50MG/ML 1000MG 1000"
        Some are bare numbers: "AARANE N 1,5" → need parser PatternF.
        """
        filgrastim_spec = _extract_de_filgrastim_microgram_spec(row)
        if filgrastim_spec.value is not None:
            return filgrastim_spec

        # Primary: parse from drug name (handles complex formats)
        drug_name = row.get("original_drug_name", "") or ""
        result = parse_spec(str(drug_name), country="DE")
        if result.value is not None:
            return result

        # Secondary: compute mg per unit from total_content / pack_size
        tc = safe_float(row.get("DE_total_content"))
        ps = safe_float(row.get("DE_pack_size"))
        if tc is not None and ps is not None and ps > 0:
            per_unit_mg = tc / ps
            # Create a synthetic spec string and parse it
            synth = f"{per_unit_mg}mg"
            return parse_spec(synth, country="DE")

        return parse_spec("", country="DE")

    def extract_pack_size(self, row: dict) -> float:
        """DE_pack_size: numeric pack quantity."""
        ps = safe_float(row.get("DE_pack_size"))
        if ps is not None and ps >= 1.0:
            return ps
        return 1.0

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "GKV Festbetrag (reference price ceiling, EUR/pack) or pharmacy "
            "retail price (AVP incl. 19% VAT). Festbetrag = max GKV "
            "reimbursement; manufacturers typically price AT this ceiling. "
            "AMNOG-negotiated prices for innovative drugs are confidential "
            "and NOT in this dataset."
        )

    def _get_spec_source_field(self) -> str:
        return "original_drug_name"


def _extract_de_filgrastim_microgram_spec(row: dict) -> SpecResult:
    text = " ".join(
        str(row.get(col) or "")
        for col in ("original_drug_name", "DE_generic_name_en", "DE_fixed_amount_group")
    )
    if "filgrastim" not in text.lower() and not _DE_FILGRASTIM_BRANDS.search(text):
        return SpecResult(None, None, False, None)

    matches = [
        safe_float(match.group(1).replace(",", ".")) for match in _DE_MICROGRAM.finditer(text)
    ]
    matches = [value for value in matches if value is not None and 10 <= value <= 2000]
    if matches:
        return SpecResult(matches[-1] * 0.001, "mg", False, "DE_FilgrastimMicrogram")

    total_content = safe_float(row.get("DE_total_content"))
    if total_content is not None and 10 <= total_content <= 2000:
        return SpecResult(total_content * 0.001, "mg", False, "DE_FilgrastimTotalContentMicrogram")

    return SpecResult(None, None, False, None)
