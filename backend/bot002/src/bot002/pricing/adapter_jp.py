"""
adapter_JP.py — Japan (NHI Drug Price Standard) pricing adapter.

Price_Raw semantics:
    JP_Price = 薬価基準 (NHI Drug Price Standard, yakka kijun).
    This is the official per-unit (per tablet/vial/ampoule) reimbursement
    price set by the Ministry of Health, Labour and Welfare (MHLW).

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   Official NHI standard price per single dosage unit.            ║
    ║   Patients pay 10-30% copay of this price.                       ║
    ║   NHI reimburses 70-90% of this price to dispensing pharmacies.   ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT the actual wholesale transaction price (typically 5-15%   ║
    ║     lower due to 薬価差益 yakka saeki / price spread).            ║
    ║   - NOT the hospital procurement cost.                            ║
    ║   - NOT the patient out-of-pocket amount (that's 10-30% of this). ║
    ║                                                                   ║
    ║ Deviation from real reimbursement: ≈ 1.0-1.15×                    ║
    ║   - Brand drugs: ≈1.0× (innovation premium protection period)     ║
    ║   - Generics: 1.05-1.15× (competitive market drives actual       ║
    ║     transaction prices below NHI standard)                        ║
    ║   - Revised every 2 years (薬価改定) to narrow the spread         ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: resolved_JP.csv
Pack_Size: Always 1.0 (NHI price is per-unit)
"""

from __future__ import annotations

__version__ = "1.0.0"


from bot002.pricing.adapter_base import BaseAdapter, safe_float
from bot002.pricing.common import parse_spec


class AdapterJP(BaseAdapter):
    COUNTRY = "JP"
    CURRENCY = "JPY"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """JP_Price is the NHI standard price per dosage unit (yen)."""
        price = safe_float(row.get("JP_Price"))
        return (price, "JP_Price")

    def extract_spec(self, row: dict):
        """Parse JP_Specification through spec_parser with NFKC + JP hooks."""
        spec_str = row.get("JP_Specification", "") or ""
        return parse_spec(str(spec_str), country="JP")

    def extract_pack_size(self, row: dict) -> float:
        """JP NHI price = per-unit. Pack_Size is always 1.0."""
        return 1.0

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "NHI Drug Price Standard (薬価基準): Official per-unit reimbursement "
            "price set by MHLW. Actual wholesale transaction price is typically "
            "5-15% lower (薬価差益). Not the patient copay (10-30% of this price)."
        )

    def _get_spec_source_field(self) -> str:
        return "JP_Specification"
