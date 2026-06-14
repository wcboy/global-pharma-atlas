import csv
import json
import math
from pathlib import Path

from bot002.pricing.adapter_fr import AdapterFR

FIXTURE = Path(__file__).parent.parent / "fixtures" / "pricing" / "FR_adapted_sample.csv"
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


def test_adapter_fr_parity():
    rows = list(csv.DictReader(FIXTURE.open()))
    assert len(rows) == 30
    adapter = AdapterFR()
    mismatches = []
    for i, row in enumerate(rows):
        input_row = {k: v for k, v in row.items() if k not in ADAPTER_COLS}
        res = adapter.adapt(input_row)
        checks = [
            (
                "price_raw",
                _close(res.price_raw, _parse_float(row["adapter_price_raw"])),
                res.price_raw,
                row["adapter_price_raw"],
            ),
            (
                "price_source",
                res.price_source == row["adapter_price_source"],
                res.price_source,
                row["adapter_price_source"],
            ),
            (
                "spec_value",
                _close(res.spec_value, _parse_float(row["adapter_spec_value"])),
                res.spec_value,
                row["adapter_spec_value"],
            ),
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
            (
                "is_liquid",
                res.is_liquid == (row["adapter_is_liquid"].strip().lower() == "true"),
                res.is_liquid,
                row["adapter_is_liquid"],
            ),
            (
                "pack_size",
                _close(res.pack_size, _parse_float(row["adapter_pack_size"])),
                res.pack_size,
                row["adapter_pack_size"],
            ),
            (
                "currency",
                res.currency == row["adapter_currency"],
                res.currency,
                row["adapter_currency"],
            ),
            (
                "warnings",
                res.warnings == json.loads(row["adapter_warnings"]),
                res.warnings,
                row["adapter_warnings"],
            ),
        ]
        for f, ok, got, want in checks:
            if not ok:
                mismatches.append((i, f, got, want))
    assert not mismatches, f"{len(mismatches)} mismatches: first 5 = {mismatches[:5]}"


def test_adapter_fr_topical_microgram_per_gram_uses_total_tube_content():
    result = AdapterFR().adapt(
        {
            "FR_Drug_Name": "SILKIS",
            "FR_Dosage_Specification": "3MICROG/G POMMADE 100G 1",
            "FR_Reimbursement_Base": "24",
            "FR_Reimbursed_Box_Count": "1",
        }
    )

    assert math.isclose(result.spec_value, 0.3)
    assert result.spec_unit == "mg"
    assert result.spec_source == "FR_Dosage_Specification_TotalContent"


def test_adapter_fr_topical_percent_per_100_uses_total_tube_content():
    result = AdapterFR().adapt(
        {
            "FR_Drug_Name": "ADAPALENE ZENTIVA",
            "FR_Dosage_Specification": "0,1 P. 100 CREME TUBE 1/30 G",
            "FR_Reimbursement_Base": "5.16",
            "FR_Reimbursed_Box_Count": "1",
        }
    )

    assert math.isclose(result.spec_value, 30.0)
    assert result.spec_unit == "mg"
    assert result.spec_source == "FR_Dosage_Specification_TotalContent"


def test_adapter_fr_topical_bare_microgram_per_gram_legacy_format():
    result = AdapterFR().adapt(
        {
            "FR_Drug_Name": "DAIVONEX",
            "FR_Dosage_Specification": "50 POMMADE 120G 1",
            "FR_Reimbursement_Base": "31.56",
            "FR_Reimbursed_Box_Count": "1",
        }
    )

    assert math.isclose(result.spec_value, 6.0)
    assert result.spec_unit == "mg"
    assert result.spec_source == "FR_Dosage_Specification_TotalContent"


def test_adapter_fr_multiplies_injection_concentration_by_container_count():
    result = AdapterFR().adapt(
        {
            "FR_Drug_Name": "AVONEX",
            "FR_Dosage_Specification": "30 MCG/0,5 ML SOL INJ STYLO 4/0,5 ML",
            "FR_Reimbursement_Base": "955.6552",
            "FR_Reimbursed_Box_Count": "1",
        }
    )

    assert math.isclose(result.spec_value, 0.12)
    assert result.spec_unit == "mg"
    assert result.pack_size == 1.0
    assert result.spec_source == "FR_Dosage_Specification_TotalContent"


def test_adapter_fr_keeps_tablet_pack_size_extraction():
    result = AdapterFR().adapt(
        {
            "FR_Drug_Name": "EXAMPLE",
            "FR_Dosage_Specification": "200 MG CPR 28",
            "FR_Reimbursement_Base": "28",
            "FR_Reimbursed_Box_Count": "1",
        }
    )

    assert result.spec_value == 200.0
    assert result.spec_unit == "mg"
    assert result.pack_size == 28.0


def test_adapter_fr_ignores_corrupted_trailing_pack_g_marker():
    result = AdapterFR().adapt(
        {
            "FR_Drug_Name": "AMARANCE G¿",
            "FR_Dosage_Specification": "AMARANCE CPR 63 G¿",
            "FR_Reimbursement_Base": "15.16",
            "FR_Reimbursed_Box_Count": "4",
        }
    )

    assert result.spec_value is None
    assert result.spec_unit is None
    assert result.pack_size == 63.0
