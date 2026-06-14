import csv
import json
import math
from pathlib import Path

from bot002.pricing.adapter_us import AdapterUS
from bot002.pricing.normalizer import compute_pricing

FIXTURE = Path(__file__).parent.parent / "fixtures" / "pricing" / "US_adapted_sample.csv"
ADAPTER_COLS = {
    "adapter_price_raw",
    "adapter_price_source",
    "adapter_spec_value",
    "adapter_spec_unit",
    "adapter_spec_source",
    "adapter_is_liquid",
    "adapter_pack_size",
    "adapter_currency",
    "adapter_warnings",
}


def _f(s):
    if s in ("", None):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _c(a, b, rel=1e-6):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return math.isclose(a, b, rel_tol=rel, abs_tol=1e-9)


def test_adapter_us_parity():
    rows = list(csv.DictReader(FIXTURE.open()))
    assert len(rows) == 30
    ad = AdapterUS()
    miss = []
    for i, row in enumerate(rows):
        inp = {k: v for k, v in row.items() if k not in ADAPTER_COLS}
        r = ad.adapt(inp)
        pairs = [
            (
                "price_raw",
                _c(r.price_raw, _f(row["adapter_price_raw"])),
                r.price_raw,
                row["adapter_price_raw"],
            ),
            (
                "price_source",
                r.price_source == row["adapter_price_source"],
                r.price_source,
                row["adapter_price_source"],
            ),
            (
                "spec_value",
                _c(r.spec_value, _f(row["adapter_spec_value"])),
                r.spec_value,
                row["adapter_spec_value"],
            ),
            (
                "spec_unit",
                (r.spec_unit or "") == row["adapter_spec_unit"],
                r.spec_unit,
                row["adapter_spec_unit"],
            ),
            (
                "spec_source",
                r.spec_source == row["adapter_spec_source"],
                r.spec_source,
                row["adapter_spec_source"],
            ),
            (
                "is_liquid",
                r.is_liquid == (row["adapter_is_liquid"].strip().lower() == "true"),
                r.is_liquid,
                row["adapter_is_liquid"],
            ),
            (
                "pack_size",
                _c(r.pack_size, _f(row["adapter_pack_size"])),
                r.pack_size,
                row["adapter_pack_size"],
            ),
            (
                "currency",
                r.currency == row["adapter_currency"],
                r.currency,
                row["adapter_currency"],
            ),
            (
                "warnings",
                r.warnings == json.loads(row["adapter_warnings"]),
                r.warnings,
                row["adapter_warnings"],
            ),
        ]
        for f, ok, got, want in pairs:
            if not ok:
                miss.append((i, f, got, want))
    assert not miss, f"{len(miss)} mismatches: first 5 = {miss[:5]}"


def test_adapter_us_tags_asp_hcpcs_proxy_scope():
    result = AdapterUS().adapt(
        {
            "US_payment_limit": "100",
            "US_strength": "10 MG",
        }
    )

    assert result.quote_unit == "HCPCS_BILLING_UNIT"
    assert result.normalization_strategy == "us_asp_per_hcpcs_billing_unit_active_content_proxy"
    assert result.quote_category == "US_ASP_HCPCS_PROXY"
    assert result.comparable_unit == "LCU_PER_HCPCS_BILLING_UNIT_PROXY"
    assert result.comparable_scope == "us_hcpcs_billing_proxy"


def test_adapter_us_asp_proxy_unit_price_is_per_hcpcs_billing_unit():
    result = AdapterUS().adapt(
        {
            "US_payment_limit": "100",
            "US_strength": "10 MG",
        }
    )
    pricing = compute_pricing(result)

    assert pricing.Unit_Price_Raw == 100.0
    assert pricing.Price_Per_DDD is None
