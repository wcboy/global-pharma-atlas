import csv
import json
import math
from pathlib import Path

from bot002.pricing.adapter_au import AdapterAU

FIXTURE = Path(__file__).parent.parent / "fixtures" / "pricing" / "AU_adapted_sample.csv"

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


def _parse_float(s):
    if s == "" or s is None:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _close(a, b, rel=1e-6):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return math.isclose(a, b, rel_tol=rel, abs_tol=1e-9)


def test_adapter_au_parity():
    rows = list(csv.DictReader(FIXTURE.open()))
    assert len(rows) == 30, f"fixture must have 30 rows, got {len(rows)}"
    adapter = AdapterAU()
    mismatches = []
    for i, row in enumerate(rows):
        # Strip adapter_* columns to reconstruct input row
        input_row = {k: v for k, v in row.items() if k not in ADAPTER_COLS}
        res = adapter.adapt(input_row)
        expected_price = _parse_float(row["adapter_price_raw"])
        expected_spec = _parse_float(row["adapter_spec_value"])
        expected_pack = _parse_float(row["adapter_pack_size"])
        expected_warnings = json.loads(row["adapter_warnings"])
        expected_is_liquid = row["adapter_is_liquid"].strip().lower() == "true"
        checks = [
            ("price_raw", _close(res.price_raw, expected_price), res.price_raw, expected_price),
            (
                "price_source",
                res.price_source == row["adapter_price_source"],
                res.price_source,
                row["adapter_price_source"],
            ),
            ("spec_value", _close(res.spec_value, expected_spec), res.spec_value, expected_spec),
            (
                "spec_unit",
                (res.spec_unit or "") == row["adapter_spec_unit"],
                res.spec_unit,
                row["adapter_spec_unit"],
            ),
            (
                "spec_source",
                res.spec_source == row["adapter_spec_source"],
                res.spec_source,
                row["adapter_spec_source"],
            ),
            ("is_liquid", res.is_liquid == expected_is_liquid, res.is_liquid, expected_is_liquid),
            ("pack_size", _close(res.pack_size, expected_pack), res.pack_size, expected_pack),
            (
                "currency",
                res.currency == row["adapter_currency"],
                res.currency,
                row["adapter_currency"],
            ),
            ("warnings", res.warnings == expected_warnings, res.warnings, expected_warnings),
        ]
        for field, ok, got, want in checks:
            if not ok:
                mismatches.append((i, field, got, want))
    assert not mismatches, f"{len(mismatches)} mismatches: first 5 = {mismatches[:5]}"


def test_adapter_au_uses_pbs_pricing_content_before_brand_name():
    adapter = AdapterAU()
    row = {
        "AU_Brand_Name": "pembrolizumab",
        "AU_Price_ExManuf_CEMP": "3823.75",
        "AU_Pricing_Content_Value": "100",
        "AU_Pricing_Content_Unit": "mg",
        "AU_Presentation_Strength_Value": "100",
        "AU_Presentation_Strength_Unit": "mg",
        "AU_Presentation_Name": "Keytruda 100 mg/4 mL injection, 4 mL vial",
        "AU_Presentation_Pack_Size": "1",
        "AU_Pack_Size": "",
    }

    result = adapter.adapt(row)

    assert result.spec_value == 100.0
    assert result.spec_unit == "mg"
    assert result.spec_source == "AU_Pricing_Content"
    assert result.pack_size == 1.0


def test_adapter_au_distinguishes_historical_50mg_keytruda_content():
    from bot002.pricing.normalizer import compute_pricing

    adapter = AdapterAU()
    row = {
        "AU_Brand_Name": "pembrolizumab",
        "AU_Price_ExManuf_CEMP": "2230.00",
        "AU_Pricing_Content_Value": "50",
        "AU_Pricing_Content_Unit": "mg",
        "AU_Presentation_Name": "Keytruda 50 mg powder for injection, 1 vial",
        "AU_Presentation_Pack_Size": "1",
    }

    pricing = compute_pricing(adapter.adapt(row))

    assert pricing.Spec_Value == 50.0
    assert pricing.Spec_Source == "AU_Pricing_Content"
    assert pricing.Unit_Price_Raw == 44.6


def test_adapter_au_multiplies_per_ml_strength_by_presentation_volume():
    result = AdapterAU().adapt(
        {
            "AU_Brand_Name": "Minirin 100 microgram/mL nasal drops solution, 2.5 mL",
            "AU_Presentation_Name": "Minirin 100 microgram/mL nasal drops solution, 2.5 mL",
            "AU_Presentation_Strength_Value": "100",
            "AU_Presentation_Strength_Unit": "microgram",
            "AU_Presentation_Pack_Size": "1",
            "AU_Price_ExManuf_CEMP": "24.86",
        }
    )

    assert math.isclose(result.spec_value, 0.25)
    assert result.spec_unit == "mg"
    assert result.spec_source == "AU_Presentation_TotalContent"


def test_adapter_au_multiplies_per_actuation_strength_by_actuation_count():
    result = AdapterAU().adapt(
        {
            "AU_Brand_Name": "Desmopressin 10 microgram/actuation nasal spray, 50 actuations",
            "AU_Presentation_Name": "Desmopressin 10 microgram/actuation nasal spray, 50 actuations",
            "AU_Price_ExManuf_CEMP": "40.0",
        }
    )

    assert math.isclose(result.spec_value, 0.5)
    assert result.spec_unit == "mg"
    assert result.spec_source == "AU_Presentation_TotalContent"
