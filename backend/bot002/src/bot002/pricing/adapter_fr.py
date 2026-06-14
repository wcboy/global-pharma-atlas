"""
adapter_FR.py — France (CNAM Reimbursement Data) pricing adapter.

Price_Raw semantics:
    Calculated: FR_Reimbursement_Base / FR_Reimbursed_Box_Count
    = Monthly average reimbursement amount per box (EUR).

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   Average per-box reimbursement base, computed from monthly      ║
    ║   nationwide aggregate data (total reimbursement amount ÷ total  ║
    ║   boxes dispensed).                                               ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT the PFHT (Prix Fabricant Hors Taxes, ex-factory price).  ║
    ║   - NOT the PRIX_TTC (Prix Public TTC, full retail price).       ║
    ║   - NOT inclusive of remise conventionnelle (manufacturer         ║
    ║     rebates to CNAM) — these are confidential.                   ║
    ║   - NOT representative of any single product when the spec       ║
    ║     groups multiple strengths/generics — the average is pulled   ║
    ║     down by cheaper generic alternatives.                        ║
    ║                                                                   ║
    ║ Deviation from real reimbursement: ≈ 0.8-1.1×                     ║
    ║   Direction varies: pulled low by generics, pulled up by brand   ║
    ║   drugs. Actual CNAM net payment may differ further due to       ║
    ║   confidential rebates.                                          ║
    ║                                                                   ║
    ║ When FR_Reimbursed_Box_Count = 0 → Price_Raw = NULL              ║
    ║   (per user directive, Q1 confirmed).                            ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: resolved_FR.csv
Spec source: FR_Dosage_Specification (e.g. "200 MG CPR 28")
    → Spec: 200 mg, Pack_Size: 28
Pack_Size: Extracted from FR_Dosage_Specification trailing number
"""

from __future__ import annotations

__version__ = "1.0.0"

import re

from bot002.pricing.adapter_base import AdapterResult, BaseAdapter, safe_float
from bot002.pricing.common import SpecResult, parse_spec

_FR_TOPICAL_FORMS = r"POMMADE|CREME|CRÈME|GEL"
_FR_MASS_PER_GRAM = re.compile(
    r"(\d+(?:\.\d+)?)\s*" r"(MG|MCG|MICROG|MICROGRAM|MICROGRAMME|MICROGRAMMES|UG|µG|μG)\s*/\s*G",
    re.IGNORECASE,
)
_FR_MASS_PER_ML = re.compile(
    r"(\d+(?:\.\d+)?)\s*"
    r"(MG|MCG|MICROG|MICROGRAM|MICROGRAMME|MICROGRAMMES|UG|µG|μG)\s*/\s*"
    r"(\d+(?:\.\d+)?)\s*ML\b",
    re.IGNORECASE,
)
_FR_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|P\.?\s*100)\b", re.IGNORECASE)
_FR_BARE_MICROGRAM_PER_GRAM = re.compile(
    rf"^\s*(\d+(?:\.\d+)?)\s+(?:{_FR_TOPICAL_FORMS})\b",
    re.IGNORECASE,
)
_FR_CORRUPTED_TRAILING_G_MARKER = re.compile(r"\b(\d+)\s+G[¿?]\s*$", re.IGNORECASE)
_FR_PACK_GRAMS = re.compile(r"(?<![A-Z])(\d+(?:\.\d+)?)\s*G\b", re.IGNORECASE)
_FR_MASS_TO_MG = {
    "MG": 1.0,
    "MCG": 0.001,
    "MICROG": 0.001,
    "MICROGRAM": 0.001,
    "MICROGRAMME": 0.001,
    "MICROGRAMMES": 0.001,
    "UG": 0.001,
    "µG": 0.001,
    "μG": 0.001,
}


def _extract_pack_from_fr_spec(spec: str) -> float:
    """Extract trailing pack size from FR_Dosage_Specification.

    Format: "200 MG CPR 28" → pack_size = 28
            "0,9% SOL INJ FL 500ML" → pack_size = 1 (ml is not pack count)
            "10 MG CPR EFF 2X10" → pack_size = 20 (2×10)

    Rules:
        - Trailing number after dosage form abbreviation = pack count
        - "NxM" patterns = N * M
        - ML/L suffixes = liquid volume, not pack count → ignore
    """
    if not spec:
        return 1.0

    spec = spec.strip().upper()

    # Pattern: "NxM" at end (e.g. "2X10" → 20)
    m = re.search(r"(\d+)\s*X\s*(\d+)\s*$", spec)
    if m:
        return max(float(int(m.group(1)) * int(m.group(2))), 1.0)

    # Pattern: trailing bare number (not followed by MG/ML/MCG/G etc.)
    m = re.search(r"\b(\d+)\s*$", spec)
    if m:
        # Ensure it's not a volume suffix (ML, L)
        before = spec[: m.start()].strip()
        if before and not re.search(r"(ML|L|MCG|MG|G|KG|UI|%)\s*$", before, re.IGNORECASE):
            return max(float(m.group(1)), 1.0)
        # If preceded by a dosage form code (CPR, GEL, etc.), it IS a pack count
        if re.search(
            r"\b(CPR|GEL|CAP|SUPP|SOL|AMP|FL|COMP|SAC|POCH|STYLO|SERING|DOS|PLAQ)\b",
            before,
            re.IGNORECASE,
        ):
            return max(float(m.group(1)), 1.0)

    return 1.0


class AdapterFR(BaseAdapter):
    COUNTRY = "FR"
    CURRENCY = "EUR"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """Calculate: FR_Reimbursement_Base / FR_Reimbursed_Box_Count.

        When Box_Count = 0 → Price_Raw = NULL (confirmed Q1).
        """
        base = safe_float(row.get("FR_Reimbursement_Base"))
        box_count = safe_float(row.get("FR_Reimbursed_Box_Count"))

        if base is None or box_count is None or box_count == 0:
            return (None, "FR_Reimbursement_Base/FR_Reimbursed_Box_Count")

        price = base / box_count
        return (round(price, 4), "FR_Reimbursement_Base/FR_Reimbursed_Box_Count")

    def adapt(self, row: dict) -> AdapterResult:
        """Override to add zero-box-count warning."""
        result = super().adapt(row)
        box_count = safe_float(row.get("FR_Reimbursed_Box_Count"))
        if box_count is not None and box_count == 0:
            result.warnings.append("FR_ZERO_BOX_COUNT")
        return result

    def extract_spec(self, row: dict):
        """Parse spec from FR_Dosage_Specification.

        Format: "200 MG CPR 28", "0,9% SOL INJ FL 500ML"
        The spec_parser FR hooks handle comma→dot decimal conversion.
        """
        self._last_spec_source = "FR_Dosage_Specification"
        spec_str = _clean_fr_dosage_spec(row.get("FR_Dosage_Specification", "") or "")
        injection_total = _extract_fr_injection_total_content(spec_str)
        if injection_total.value is not None:
            self._last_spec_source = "FR_Dosage_Specification_TotalContent"
            return injection_total
        total_content = _extract_fr_topical_total_content(spec_str)
        if total_content.value is not None:
            self._last_spec_source = "FR_Dosage_Specification_TotalContent"
            return total_content
        return parse_spec(spec_str, country="FR")

    def extract_pack_size(self, row: dict) -> float:
        """Extract trailing count from FR_Dosage_Specification."""
        spec_str = _clean_fr_dosage_spec(row.get("FR_Dosage_Specification", "") or "")
        return _extract_pack_from_fr_spec(spec_str)

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "CNAM monthly average reimbursement per box (EUR): "
            "Reimbursement_Base / Box_Count. Statistical average pulled "
            "down by generics. Does NOT include confidential remise "
            "conventionnelle rebates. NOT the PFHT or PRIX_TTC."
        )

    def _get_spec_source_field(self) -> str:
        return getattr(self, "_last_spec_source", "FR_Dosage_Specification")


def _extract_fr_topical_total_content(spec: str) -> SpecResult:
    if not spec:
        return SpecResult(None, None, False, None)

    normalized = spec.replace(",", ".").strip().upper()
    pack_grams = _extract_fr_pack_grams(normalized)
    if pack_grams is None:
        return SpecResult(None, None, False, None)

    mass_match = _FR_MASS_PER_GRAM.search(normalized)
    if mass_match:
        value = safe_float(mass_match.group(1))
        unit = mass_match.group(2).upper()
        if value is None:
            return SpecResult(None, None, False, None)
        return SpecResult(
            value=value * _FR_MASS_TO_MG[unit] * pack_grams,
            unit="mg",
            is_liquid=False,
            method="FR_TopicalTotalContent",
        )

    if re.search(rf"\b(?:{_FR_TOPICAL_FORMS})\b", normalized, re.IGNORECASE):
        percent_match = _FR_PERCENT.search(normalized)
        if percent_match:
            percent = safe_float(percent_match.group(1))
            if percent is not None:
                return SpecResult(
                    value=pack_grams * 1000.0 * (percent / 100.0),
                    unit="mg",
                    is_liquid=False,
                    method="FR_TopicalTotalContent",
                )

        bare_match = _FR_BARE_MICROGRAM_PER_GRAM.search(normalized)
        if bare_match:
            microgram_per_gram = safe_float(bare_match.group(1))
            if microgram_per_gram is not None:
                return SpecResult(
                    value=microgram_per_gram * 0.001 * pack_grams,
                    unit="mg",
                    is_liquid=False,
                    method="FR_TopicalTotalContent",
                )

    return SpecResult(None, None, False, None)


def _extract_fr_injection_total_content(spec: str) -> SpecResult:
    if not spec:
        return SpecResult(None, None, False, None)

    normalized = spec.replace(",", ".").strip().upper()
    if "INJ" not in normalized:
        return SpecResult(None, None, False, None)

    mass_match = _FR_MASS_PER_ML.search(normalized)
    if not mass_match:
        return SpecResult(None, None, False, None)

    active_value = safe_float(mass_match.group(1))
    active_unit = mass_match.group(2).upper()
    denominator_ml = safe_float(mass_match.group(3))
    if active_value is None or denominator_ml is None or denominator_ml <= 0:
        return SpecResult(None, None, False, None)

    count_pattern = re.compile(
        rf"\b(\d+(?:\.\d+)?)\s*/\s*{re.escape(mass_match.group(3))}\s*ML\b",
        re.IGNORECASE,
    )
    counts = [
        safe_float(match.group(1))
        for match in count_pattern.finditer(normalized, pos=mass_match.end())
    ]
    counts = [value for value in counts if value is not None and value > 0]
    if not counts:
        return SpecResult(None, None, False, None)

    return SpecResult(
        value=active_value * _FR_MASS_TO_MG[active_unit] * counts[-1],
        unit="mg",
        is_liquid=True,
        method="FR_InjectionTotalContent",
    )


def _clean_fr_dosage_spec(spec: object) -> str:
    text = str(spec or "").strip()
    return _FR_CORRUPTED_TRAILING_G_MARKER.sub(r"\1", text)


def _extract_fr_pack_grams(spec: str) -> float | None:
    candidates = [safe_float(match.group(1)) for match in _FR_PACK_GRAMS.finditer(spec)]
    candidates = [value for value in candidates if value is not None and value > 0]
    return candidates[-1] if candidates else None
