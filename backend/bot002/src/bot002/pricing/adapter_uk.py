"""
adapter_UK.py — United Kingdom (NHS Drug Tariff) pricing adapter.

Price_Raw semantics:
    UK_price_gbp = Drug Tariff price (pence, stored as GBP).
    This is the basic NHS reimbursement price for community pharmacies
    from the NHS Drug Tariff (dm+d / NHSBSA).

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   NHS Drug Tariff reimbursement price per pack in GBP.           ║
    ║   The amount NHS pays community pharmacies for dispensing.       ║
    ║   For generic drugs, this is the Category M tariff price.        ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT the net price after VPAS rebates (~15-27% for branded    ║
    ║     drugs under the Voluntary Scheme).                           ║
    ║   - NOT the net price after PAS (Patient Access Scheme) — these  ║
    ║     discounts are strictly confidential (30-60% off for high-    ║
    ║     cost innovative drugs like PD-1/CAR-T).                      ║
    ║   - NOT the hospital procurement price.                          ║
    ║                                                                   ║
    ║ Deviation from real reimbursement:                                ║
    ║   - Generic (Cat M): ≈ 1.0× (tariff ≈ actual cost)              ║
    ║   - Branded (VPAS):  1.15-1.30× (VPAS rebate 15-27%)            ║
    ║   - High-cost PAS:   1.5-2.5× (PAS discount 30-60%)             ║
    ║   - Orphan (HST):    2.0-3.0× (Managed Access Agreement)        ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: resolved_UK.csv
Spec source: UK_strength (e.g. "500mg", "10mg/5ml")
Pack_Size: UK_pack_size_raw (e.g. 28, 56, 100)
"""

from __future__ import annotations

__version__ = "1.0.0"

import re

from bot002.pricing.adapter_base import BaseAdapter, safe_float
from bot002.pricing.common import parse_spec


class AdapterUK(BaseAdapter):
    COUNTRY = "UK"
    CURRENCY = "GBP"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """UK_price_gbp: Drug Tariff price per pack in GBP."""
        price = safe_float(row.get("UK_price_gbp"))
        return (price, "UK_price_gbp")

    def extract_spec(self, row: dict):
        """Parse UK_strength through spec_parser."""
        spec_str = row.get("UK_strength", "") or ""
        return parse_spec(str(spec_str), country="UK")

    def extract_pack_size(self, row: dict) -> float:
        """Extract from UK_pack_size_raw.

        UK_pack_size_raw may be numeric (28, 56) or contain text
        (e.g. "28 tablet", "100ml"). Extract leading number.
        """
        raw = row.get("UK_pack_size_raw")
        if raw is None:
            return 1.0

        # Try direct numeric
        num = safe_float(raw)
        if num is not None and num >= 1.0:
            return num

        # Try extracting leading number from string like "28 tablet"
        if isinstance(raw, str):
            m = re.match(r"(\d+(?:\.\d+)?)", raw.strip())
            if m:
                val = float(m.group(1))
                return max(val, 1.0)

        return 1.0

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "NHS Drug Tariff price (GBP per pack): NHS reimbursement to "
            "community pharmacies. Generic drugs ≈ actual cost. Branded drugs "
            "may have confidential VPAS rebates (15-27%). High-cost innovative "
            "drugs (PAS) may be 30-60% lower than tariff price in practice."
        )

    def _get_spec_source_field(self) -> str:
        return "UK_strength"
