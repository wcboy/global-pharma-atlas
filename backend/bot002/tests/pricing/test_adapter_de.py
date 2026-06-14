import csv
import json
import math
from pathlib import Path

from bot002.pricing.adapter_de import AdapterDE
from bot002.pricing.normalizer import compute_pricing

FIXTURE = Path(__file__).parent.parent / "fixtures" / "pricing" / "DE_adapted_sample.csv"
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


def test_adapter_de_parity():
    rows = list(csv.DictReader(FIXTURE.open()))
    assert len(rows) == 30
    ad = AdapterDE()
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


def test_adapter_de_filgrastim_mio_dot_microgram_not_decimal_fragment():
    result = AdapterDE().adapt(
        {
            "original_drug_name": "NEUPOGEN 30MIO.E.300UG/0.5 300",
            "DE_generic_name_en": "NEUPOGEN 30MIO.E.300UG/0.5 300",
            "DE_pack_size": "5",
            "DE_fixed_amount": "555.60",
            "DE_fixed_amount_group": "Filgrastim, Gruppe 1",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 0.3)
    assert result.spec_unit == "mg"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 370.4)


def test_adapter_de_filgrastim_total_content_is_microgram_per_unit():
    result = AdapterDE().adapt(
        {
            "original_drug_name": "NEUPOGEN 30 MIO.E. FS KONZ",
            "DE_generic_name_en": "NEUPOGEN 30 MIO.E. FS KONZ",
            "DE_pack_size": "5",
            "DE_total_content": "300",
            "DE_fixed_amount": "262.28",
            "DE_fixed_amount_group": "Filgrastim, Gruppe 1",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 0.3)
    assert result.spec_unit == "mg"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 174.85333333333332)
