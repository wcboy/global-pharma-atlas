import csv
import json
import math
from pathlib import Path

from bot002.pricing.adapter_it import AdapterIT

FIXTURE = Path(__file__).parent.parent / "fixtures" / "pricing" / "IT_adapted_sample.csv"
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


def test_adapter_it_parity():
    rows = list(csv.DictReader(FIXTURE.open()))
    assert len(rows) == 30
    a = AdapterIT()
    miss = []
    for i, row in enumerate(rows):
        inp = {k: v for k, v in row.items() if k not in ADAPTER_COLS}
        r = a.adapt(inp)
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


def test_adapter_it_multiplies_mg_per_ml_by_container_volume():
    result = AdapterIT().adapt(
        {
            "IT_Group_Description": "ARIPIPRAZOLO 1MG/ML 150ML USO ORALE",
            "IT_Name_and_Package": "ABILIFY*orale soluz 1 flacone 150 ml 1 mg/ml",
            "IT_Public_Price": "125,12",
        }
    )

    assert math.isclose(result.spec_value, 150.0)
    assert result.spec_unit == "mg"


def test_adapter_it_multiplies_concentration_with_denominator_by_container_volume():
    result = AdapterIT().adapt(
        {
            "IT_Group_Description": "AMOXICILLINA 250MG/5ML 100ML USO ORALE",
            "IT_Name_and_Package": "AMOXICILLINA*sosp orale 100 ml 250 mg/5 ml",
            "IT_Public_Price": "6,50",
        }
    )

    assert math.isclose(result.spec_value, 5000.0)
    assert result.spec_unit == "mg"


def test_adapter_it_does_not_multiply_fixed_combination_concentration():
    result = AdapterIT().adapt(
        {
            "IT_Group_Description": "AMOXICILLINA+ACIDO CLAVULANICO 80+11,4MG/ML 70ML USO ORALE",
            "IT_Name_and_Package": "ABIOCLAV*polv sosp 70 ml 400 mg + 57 mg/5 ml",
            "IT_Public_Price": "6,42",
        }
    )

    assert math.isclose(result.spec_value, 11.4)
    assert result.spec_unit == "mg"
