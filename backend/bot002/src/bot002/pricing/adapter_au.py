"""
adapter_AU.py — Australia (PBS Ex-Manufacturer CEMP) pricing adapter.

Price_Raw semantics:
    AU_Price_ExManuf_CEMP = Ex-Manufacturer Price (Commonwealth
    Ex-Manufacturer Price, including GST where applicable).

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   The ex-factory (manufacturer's selling) price per pack.       ║
    ║   This is the lowest-tier public price in the Australian PBS     ║
    ║   pricing chain, before wholesale markup and pharmacy margin.    ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT the Dispensed Price for Max Quantity (DPMQ) — that        ║
    ║     includes wholesale + pharmacy margins (≈ 2-3× CEMP).        ║
    ║   - NOT the price to pharmacist (AU_Price_To_Pharmacist).        ║
    ║   - NOT the patient copayment (general $31.60 or concessional    ║
    ║     $7.70 as of 2025).                                           ║
    ║   - NOT the net price after confidential Deed of Agreement       ║
    ║     discounts (PBS-listed high-cost drugs may have 10-40%        ║
    ║     secret discounts).                                           ║
    ║                                                                   ║
    ║ Deviation from real reimbursement: ≈ 1.0×                         ║
    ║   Since CEMP IS the ex-factory price, it already represents      ║
    ║   the baseline. Deed discounts are NOT reflected.                ║
    ║   Note: DB also contains AU_Price_DPMQ, AU_Price_To_Pharmacist,  ║
    ║   AU_Price_Pharmacist — we deliberately use CEMP (lowest layer). ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: resolved_AU.csv
Spec source: AU_Brand_Name (embedded spec, e.g. "Aciclovir 200 mg tablet, 90")
Pack_Size: AU_Pack_Size (numeric, e.g. 5, 100, 90)
"""

from __future__ import annotations

__version__ = "1.0.0"

import re

from bot002.pricing.adapter_base import BaseAdapter, safe_float
from bot002.pricing.common import SpecResult, parse_spec

_AU_MASS_PER_VOLUME = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*"
    r"(mg|g|mcg|ug|µg|μg|microg|microgram|micrograms)\s*/\s*"
    r"(\d+(?:\.\d+)?|\.\d+)?\s*(ml|mL|l|L)\b",
    re.IGNORECASE,
)
_AU_MASS_PER_ACTUATION = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*"
    r"(mg|g|mcg|ug|µg|μg|microg|microgram|micrograms)\s*/\s*"
    r"(actuation|actuations|dose|doses|spray|sprays)\b",
    re.IGNORECASE,
)
_AU_VOLUME = re.compile(r"(\d+(?:\.\d+)?|\.\d+)\s*(ml|mL|l|L)\b", re.IGNORECASE)
_AU_ACTUATION_COUNT = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*(actuation|actuations|dose|doses|spray|sprays)\b",
    re.IGNORECASE,
)
_AU_MASS_TO_MG = {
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


class AdapterAU(BaseAdapter):
    COUNTRY = "AU"
    CURRENCY = "AUD"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """AU_Price_ExManuf_CEMP: Ex-factory price per pack (AUD).

        Deliberately choosing CEMP (lowest tier) over DPMQ/Pharmacist prices.
        Available price hierarchy: CEMP < To_Pharmacist < Pharmacist < DPMQ.
        """
        price = safe_float(row.get("AU_Price_ExManuf_CEMP"))
        return (price, "AU_Price_ExManuf_CEMP")

    def extract_spec(self, row: dict):
        """Extract PBS presentation strength before falling back to name text.

        Newer AU ETL rows preserve PBS pricing content and product
        presentation fields. Those fields are authoritative for vial/tablet
        strength and avoid treating `Dim_Drug.unit_size_mg` as an ATC package
        fallback. Older rows still fall back to AU_Brand_Name, e.g.:
            "Dilaudid-HP 50 mg/5 mL injection: solution, 5 x 5 mL ampoules"
            "Diamox 250 mg uncoated tablet, 100"
            "Aciclovir (GenRx) 200 mg tablet, 90"
        """
        self._last_spec_source = "AU_Brand_Name"

        result = self._parse_value_unit(row, "AU_Pricing_Content_Value", "AU_Pricing_Content_Unit")
        if result.value is not None:
            self._last_spec_source = "AU_Pricing_Content"
            return result

        total_content = self._extract_total_content(row)
        if total_content.value is not None:
            self._last_spec_source = (
                "AU_Presentation_TotalContent"
                if row.get("AU_Presentation_Name")
                else "AU_Brand_Name"
            )
            return total_content

        result = self._parse_value_unit(
            row, "AU_Presentation_Strength_Value", "AU_Presentation_Strength_Unit"
        )
        if result.value is not None:
            self._last_spec_source = "AU_Presentation_Strength"
            return result

        presentation = row.get("AU_Presentation_Name", "") or ""
        result = parse_spec(str(presentation), country="AU")
        if result.value is not None:
            self._last_spec_source = "AU_Presentation_Name"
            return result

        brand = row.get("AU_Brand_Name", "") or ""
        return parse_spec(str(brand), country="AU")

    def extract_pack_size(self, row: dict) -> float:
        """PBS presentation pack size before legacy AU_Pack_Size."""
        for col in ("AU_Presentation_Pack_Size", "AU_Pack_Size"):
            ps = safe_float(row.get(col))
            if ps is not None and ps >= 1.0:
                return ps
        return 1.0

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "PBS Ex-Manufacturer Price (CEMP, AUD/pack): Factory selling price "
            "before wholesale/pharmacy margins. Lowest-tier public price. "
            "DPMQ ≈ 2-3× of CEMP. Deed of Agreement discounts for high-cost "
            "drugs are confidential and NOT reflected."
        )

    def _get_spec_source_field(self) -> str:
        return getattr(self, "_last_spec_source", "AU_Brand_Name")

    @staticmethod
    def _parse_value_unit(row: dict, value_col: str, unit_col: str) -> SpecResult:
        value = safe_float(row.get(value_col))
        unit = str(row.get(unit_col) or "").strip()
        if value is None or value <= 0 or not unit:
            return SpecResult(None, None, False, None)
        return parse_spec(f"{value:g} {unit}", country="AU")

    @staticmethod
    def _extract_total_content(row: dict) -> SpecResult:
        text = " ".join(
            str(row.get(col) or "")
            for col in ("AU_Presentation_Name", "AU_Brand_Name")
            if row.get(col)
        )
        if not text:
            return SpecResult(None, None, False, None)

        actuation = _AU_MASS_PER_ACTUATION.search(text)
        if actuation:
            mass_value = safe_float(actuation.group(1))
            mass_unit = actuation.group(2).lower()
            count = _extract_au_actuation_count(text, start=actuation.end())
            if mass_value is not None and count is not None:
                return SpecResult(
                    value=mass_value * _AU_MASS_TO_MG[mass_unit] * count,
                    unit="mg",
                    is_liquid=True,
                    method="AU_TotalContent",
                )

        concentration = _AU_MASS_PER_VOLUME.search(text)
        if concentration:
            mass_value = safe_float(concentration.group(1))
            mass_unit = concentration.group(2).lower()
            denom_value = safe_float(concentration.group(3), default=1.0)
            denom_unit = concentration.group(4).lower()
            container_ml = _extract_au_volume_ml(text, start=concentration.end())
            if mass_value is not None and denom_value is not None and container_ml is not None:
                denom_ml = denom_value * (1000.0 if denom_unit == "l" else 1.0)
                total_mg = mass_value * _AU_MASS_TO_MG[mass_unit] / denom_ml * container_ml
                return SpecResult(
                    value=total_mg,
                    unit="mg",
                    is_liquid=True,
                    method="AU_TotalContent",
                )

        return SpecResult(None, None, False, None)


def _extract_au_volume_ml(text: str, *, start: int) -> float | None:
    candidates: list[float] = []
    for match in _AU_VOLUME.finditer(text, pos=start):
        value = safe_float(match.group(1))
        unit = match.group(2).lower()
        if value is not None and value > 0:
            candidates.append(value * (1000.0 if unit == "l" else 1.0))
    return candidates[-1] if candidates else None


def _extract_au_actuation_count(text: str, *, start: int) -> float | None:
    candidates: list[float] = []
    for match in _AU_ACTUATION_COUNT.finditer(text, pos=start):
        value = safe_float(match.group(1))
        if value is not None and value > 0:
            candidates.append(value)
    return candidates[-1] if candidates else None
