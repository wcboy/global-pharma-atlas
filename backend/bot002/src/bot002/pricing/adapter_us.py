"""
adapter_US.py — United States (Medicare Part B ASP+6%) pricing adapter.

Price_Raw semantics:
    US_payment_limit = Medicare Part B Payment Limit.
    For most drugs: ASP (Average Sales Price) + 6%.

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   Medicare Part B allowable payment per billing unit (HCPCS).    ║
    ║   Calculated as ASP + 6% in most cases. This is the amount      ║
    ║   Medicare pays providers for Part B drugs (administered in      ║
    ║   physician offices or hospital outpatient settings).            ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT the WAC (Wholesale Acquisition Cost, ~list price).       ║
    ║     ASP is typically 50-85% of WAC after rebates/discounts.     ║
    ║   - NOT the price for Medicare Part D (retail drugs).             ║
    ║   - NOT the Medicaid price (23.1% mandatory rebate below ASP).   ║
    ║   - NOT the 340B price (ceiling price ≈ 25-50% of WAC).         ║
    ║   - NOT the patient copayment (typically 20% of payment_limit).  ║
    ║   - NOT the commercial insurance price (negotiated separately).  ║
    ║                                                                   ║
    ║ Deviation from real reimbursement:                                ║
    ║   The US has NO single "real" price — it varies by channel:      ║
    ║   - Medicare Part B: = payment_limit (by definition)             ║
    ║   - Medicaid:        ≈ 0.40-0.70× of payment_limit              ║
    ║   - 340B:            ≈ 0.10-0.40× (deepest discount)            ║
    ║   - Commercial:      ≈ 1.0-2.0× (higher, negotiated)            ║
    ║   - Cash (GoodRx):   ≈ 0.5-3.0× (highly variable)              ║
    ║                                                                   ║
    ║ SPECIAL NOTE: US is the ONLY country where the same drug's       ║
    ║ effective price can vary by 5-10× depending on payer channel.    ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: resolved_US.csv
Spec source: US_strength (e.g. "250 MG", "10 MG", "0.25 MG", "1 ML")
    99.2% coverage.
Pack_Size: US_bill_units_pkg (3.2% coverage) or 1.0 (default).
    US payment_limit is already per billing unit, so Pack_Size
    is conceptually 1.0 unless bill_units_pkg indicates multi-unit.

Special fields (alternative payment limits — stored in warnings):
    US_vaccine_limit, US_blood_limit, US_dme_infusion_limit
    These apply to special drug categories (vaccines, blood products, DME).
"""

from __future__ import annotations

__version__ = "1.0.0"


from bot002.pricing.adapter_base import AdapterResult, BaseAdapter, safe_float
from bot002.pricing.common import parse_spec


class AdapterUS(BaseAdapter):
    COUNTRY = "US"
    CURRENCY = "USD"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """US_payment_limit: ASP+6% per billing unit (USD).

        Fallback chain: payment_limit → vaccine_limit → blood_limit
                        → dme_infusion_limit.
        """
        # Primary: standard ASP+6% payment limit
        price = safe_float(row.get("US_payment_limit"))
        if price is not None and price > 0:
            return (price, "US_payment_limit")

        # Fallback: vaccine-specific limit
        vaccine = safe_float(row.get("US_vaccine_limit"))
        if vaccine is not None and vaccine > 0:
            return (vaccine, "US_vaccine_limit")

        # Fallback: blood product limit
        blood = safe_float(row.get("US_blood_limit"))
        if blood is not None and blood > 0:
            return (blood, "US_blood_limit")

        # Fallback: DME/infusion limit
        dme = safe_float(row.get("US_dme_infusion_limit"))
        if dme is not None and dme > 0:
            return (dme, "US_dme_infusion_limit")

        return (None, "US_payment_limit")

    def adapt(self, row: dict) -> AdapterResult:
        """Override to tag alternative price sources."""
        result = super().adapt(row)
        if result.price_source != "US_payment_limit" and result.price_raw is not None:
            result.warnings.append(f"US_ALT_PRICE:{result.price_source}")
        return result

    def extract_spec(self, row: dict):
        """Parse US_strength (e.g. '250 MG', '10 MG', '1 ML')."""
        spec_str = row.get("US_strength", "") or ""
        return parse_spec(str(spec_str), country="US")

    def extract_pack_size(self, row: dict) -> float:
        """US payment_limit is per billing unit → Pack_Size = 1.0.

        US_bill_units_pkg (3.2% coverage) could provide multi-unit
        info, but since payment_limit is already per billing unit,
        we keep pack_size = 1.0 for consistency.
        """
        return 1.0

    def extract_quote_unit(self, row: dict) -> str:
        return "HCPCS_BILLING_UNIT"

    def normalization_strategy(self, row: dict) -> str:
        return "us_asp_per_hcpcs_billing_unit_active_content_proxy"

    def quote_category(self, row: dict, result: AdapterResult) -> str:
        return "US_ASP_HCPCS_PROXY"

    def comparable_unit(self, row: dict, result: AdapterResult) -> str:
        return "LCU_PER_HCPCS_BILLING_UNIT_PROXY"

    def comparable_scope(self, row: dict, result: AdapterResult) -> str:
        return "us_hcpcs_billing_proxy"

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "Medicare Part B Payment Limit (ASP+6%, USD/billing unit): "
            "Amount Medicare pays providers per HCPCS billing unit. "
            "ONLY represents Medicare Part B. Same drug may cost "
            "0.1-3.0× in other channels (Medicaid, 340B, commercial, cash). "
            "US has NO single national drug price."
        )

    def _get_spec_source_field(self) -> str:
        return "US_strength"
