"""
price_normalizer.py — Derive Unit_Price_Raw and Price_Per_DDD.

Pipeline position:
    resolved_{CC}.csv → adapter.adapt(row) → AdapterResult
        → PriceNormalizer.compute(row, adapter_result) → PricingRow

Derived fields:
    Unit_Price_Raw  = Price_Raw / (Pack_Size × Spec_Value)
    Price_Per_DDD   = Unit_Price_Raw × DDD_in_spec_unit

Edge cases:
    - Division by zero (Spec_Value=0, Pack_Size=0) → NULL
    - Missing DDD or incompatible DDD_UOM → NULL
    - Negative prices already filtered by adapter layer

DDD unit compatibility matrix:
    ┌──────────┬────────────────────────────────────────┐
    │ DDD_UOM  │ Compatible Spec_Unit(s)                │
    ├──────────┼────────────────────────────────────────┤
    │ mg       │ mg, implicit_mg                        │
    │ g        │ mg, implicit_mg (×1000)                │
    │ mcg      │ mg, implicit_mg (×0.001)               │
    │ U        │ u                                      │
    │ MU       │ u (×1e6)                               │
    │ TU       │ u (×1e3)                               │
    │ ml       │ ml                                     │
    │ tablet   │ SKIP (dimensionless)                   │
    │ mmol     │ SKIP (molar, no mass equiv)            │
    │ LSU      │ SKIP (lipase units, non-standard)      │
    └──────────┴────────────────────────────────────────┘
"""

from __future__ import annotations

__version__ = "1.0.0"

import csv
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from bot002.pricing.spec_parser import SpecResult  # noqa: F401

# ── DDD unit conversion ─────────────────────────────────────────────────────


# Map DDD_UOM → (factor_to_mg, factor_to_u, factor_to_ml)
# Only ONE of the three will be non-None for any valid UOM.
_DDD_CONVERSION: dict[str, dict[str, float]] = {
    # mass-based → mg
    "mg": {"mg": 1.0},
    "g": {"mg": 1000.0},
    "mcg": {"mg": 0.001},
    # unit-based → u
    "U": {"u": 1.0},
    "MU": {"u": 1_000_000.0},
    "TU": {"u": 1_000.0},
    # volume-based → ml
    "ml": {"ml": 1.0},
}

# Spec units that are treated as mg-equivalent
_MG_COMPATIBLE = {"mg", "implicit_mg"}


def convert_ddd_to_spec_unit(
    ddd_value: float,
    ddd_uom: str,
    spec_unit: str,
) -> float | None:
    """Convert DDD value to the same dimension as spec_unit.

    Returns:
        Converted DDD value in spec_unit dimension, or None if incompatible.

    Examples:
        >>> convert_ddd_to_spec_unit(10.0, "mg", "mg")
        10.0
        >>> convert_ddd_to_spec_unit(0.5, "g", "mg")
        500.0
        >>> convert_ddd_to_spec_unit(2.0, "MU", "u")
        2000000.0
        >>> convert_ddd_to_spec_unit(1.0, "tablet", "mg")  # incompatible
    """
    conv = _DDD_CONVERSION.get(ddd_uom)
    if conv is None:
        return None  # Unknown or incompatible UOM (tablet, mmol, LSU)

    # Check dimension compatibility
    if "mg" in conv and spec_unit in _MG_COMPATIBLE:
        return ddd_value * conv["mg"]
    if "u" in conv and spec_unit == "u":
        return ddd_value * conv["u"]
    if "ml" in conv and spec_unit == "ml":
        return ddd_value * conv["ml"]

    # Dimension mismatch (e.g., DDD=mg but spec_unit=ml)
    return None


def _ddd_route_group(ddd_route: str) -> str | None:
    route = str(ddd_route or "").strip().strip('"').lower()
    if not route:
        return None
    if route == "o" or route.startswith("oral"):
        return "Oral"
    if route == "p" or route.startswith("parenteral"):
        return "Parenteral"
    if route.startswith("inhal"):
        return "Inhalation"
    return None


def is_ddd_route_compatible(ddd_route: str, route_group: str | None) -> bool:
    """Return whether a WHO DDD route can be applied to a priced row route.

    Unknown WHO route codes are not blocked here because some ATC DDD routes
    are more granular than the dashboard route groups. Recognized routes are
    gated strictly to avoid applying oral DDDs to injections or vice versa.
    """
    expected = _ddd_route_group(ddd_route)
    if expected is None:
        return True
    if not route_group:
        return True
    return expected == route_group


# ── DDD Lookup ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class DDDInfo:
    """DDD record from ROOT table."""

    ddd_value: float
    ddd_uom: str
    ddd_route: str


def build_ddd_lookup(root_csv: Path) -> dict[str, DDDInfo]:
    """Build {Drug_ID: DDDInfo} from 001_ROOT_EXPANDED.csv.

    Only includes rows where ddd, ddd_uom are both non-empty.
    """
    lookup: dict[str, DDDInfo] = {}
    with open(root_csv, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            drug_id = row.get("Drug_ID", "").strip()
            ddd_raw = row.get("ddd", "").strip()
            ddd_uom = row.get("ddd_uom", "").strip()
            ddd_route = row.get("ddd_route", "").strip()

            if not drug_id or not ddd_raw or not ddd_uom:
                continue
            if ddd_raw.lower() in ("nan", "n/a", "", "-"):
                continue

            try:
                ddd_val = float(ddd_raw)
                if math.isnan(ddd_val) or ddd_val <= 0:
                    continue
            except (ValueError, OverflowError):
                continue

            lookup[drug_id] = DDDInfo(
                ddd_value=ddd_val,
                ddd_uom=ddd_uom,
                ddd_route=ddd_route,
            )
    return lookup


# ── Core computation ─────────────────────────────────────────────────────────


@dataclass
class PricingResult:
    """Computed pricing fields to be appended to each output row."""

    Price_Raw: float | None = None
    Spec_Value: float | None = None
    Spec_Unit: str | None = None
    Pack_Size: float = 1.0
    Is_Liquid: bool = False
    Unit_Price_Raw: float | None = None
    Price_Per_DDD: float | None = None
    Price_Source: str = ""
    Spec_Source: str = ""
    Price_Semantics: str = ""
    Currency: str = ""
    Quote_Unit: str = ""
    Normalization_Strategy: str = ""
    Quote_Category: str = ""
    Comparable_Unit: str = ""
    Comparable_Scope: str = ""
    Country_Pipeline: str = ""
    Pricing_Evidence: str = ""
    Adapter_Warnings: str = ""


def _safe_div(numerator: float, denominator: float) -> float | None:
    """Safe division: returns None for zero/negative denominator."""
    if denominator <= 0:
        return None
    result = numerator / denominator
    if math.isinf(result) or math.isnan(result):
        return None
    return result


def _is_hcpcs_billing_proxy(pr: PricingResult) -> bool:
    return (
        pr.Quote_Category == "US_ASP_HCPCS_PROXY"
        and pr.Quote_Unit == "HCPCS_BILLING_UNIT"
        and pr.Comparable_Unit == "LCU_PER_HCPCS_BILLING_UNIT_PROXY"
    )


def compute_pricing(
    adapter_result,  # AdapterResult from adapter.adapt()
    ddd_info: DDDInfo | None = None,
    *,
    route_group: str | None = None,
) -> PricingResult:
    """Compute Unit_Price_Raw and Price_Per_DDD from adapter output + DDD.

    Args:
        adapter_result: AdapterResult from country adapter.
        ddd_info: DDDInfo from ROOT lookup, or None if unmapped.

    Returns:
        PricingResult with all computed fields.
    """
    pr = PricingResult(
        Price_Raw=adapter_result.price_raw,
        Spec_Value=adapter_result.spec_value,
        Spec_Unit=adapter_result.spec_unit,
        Pack_Size=adapter_result.pack_size,
        Is_Liquid=adapter_result.is_liquid,
        Price_Source=adapter_result.price_source,
        Spec_Source=adapter_result.spec_source,
        Price_Semantics=adapter_result.price_semantics,
        Currency=adapter_result.currency,
        Quote_Unit=adapter_result.quote_unit,
        Normalization_Strategy=adapter_result.normalization_strategy,
        Quote_Category=adapter_result.quote_category,
        Comparable_Unit=adapter_result.comparable_unit,
        Comparable_Scope=adapter_result.comparable_scope,
        Country_Pipeline=adapter_result.country_pipeline,
        Pricing_Evidence=adapter_result.pricing_evidence,
        Adapter_Warnings="; ".join(adapter_result.warnings) if adapter_result.warnings else "",
    )

    # ── Unit_Price_Raw ───────────────────────────────────────────────
    # = Price_Raw / (Pack_Size × Spec_Value)
    if pr.Price_Raw is not None and _is_hcpcs_billing_proxy(pr):
        pr.Unit_Price_Raw = pr.Price_Raw
    elif (
        pr.Price_Raw is not None
        and pr.Spec_Value is not None
        and pr.Spec_Value > 0
        and pr.Pack_Size > 0
        and not pr.Normalization_Strategy.endswith("_unresolved_content")
    ):
        pr.Unit_Price_Raw = _safe_div(pr.Price_Raw, pr.Pack_Size * pr.Spec_Value)

    # ── Price_Per_DDD ────────────────────────────────────────────────
    # = Unit_Price_Raw × DDD_in_spec_unit
    if (
        pr.Unit_Price_Raw is not None
        and ddd_info is not None
        and pr.Spec_Unit
        and not _is_hcpcs_billing_proxy(pr)
        and is_ddd_route_compatible(ddd_info.ddd_route, route_group)
    ):
        ddd_converted = convert_ddd_to_spec_unit(ddd_info.ddd_value, ddd_info.ddd_uom, pr.Spec_Unit)
        if ddd_converted is not None and ddd_converted > 0:
            pr.Price_Per_DDD = pr.Unit_Price_Raw * ddd_converted

    return pr


# ── Output columns ───────────────────────────────────────────────────────────

PRICING_COLUMNS = [
    "Price_Raw",
    "Spec_Value",
    "Spec_Unit",
    "Pack_Size",
    "Is_Liquid",
    "Unit_Price_Raw",
    "Price_Per_DDD",
    "Price_Source",
    "Spec_Source",
    "Price_Semantics",
    "Currency",
    "Quote_Unit",
    "Normalization_Strategy",
    "Quote_Category",
    "Comparable_Unit",
    "Comparable_Scope",
    "Country_Pipeline",
    "Pricing_Evidence",
    "Adapter_Warnings",
]


def pricing_result_to_dict(pr: PricingResult) -> dict:
    """Convert PricingResult to a dict for CSV output."""
    d = asdict(pr)
    # Round floats to 6 decimals for readability
    for k in ("Price_Raw", "Spec_Value", "Unit_Price_Raw", "Price_Per_DDD"):
        if d[k] is not None:
            d[k] = round(d[k], 6)
    return d
