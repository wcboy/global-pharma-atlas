import csv
import json
import math
from pathlib import Path

from bot002.pricing.adapter_kr import AdapterKR

FIXTURE = Path(__file__).parent.parent / "fixtures" / "pricing" / "KR_adapted_sample.csv"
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


def test_adapter_kr_parity():
    rows = list(csv.DictReader(FIXTURE.open()))
    assert len(rows) == 30
    ad = AdapterKR()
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


def test_adapter_kr_prefers_total_amount_before_parenthetical_concentration():
    result = AdapterKR().adapt(
        {
            "KR_Ingredient_Code": "242830BIJ",
            "KR_Ingredient_Spec": "0.6g(0.12mg/mL)",
            "KR_Weighted_Average_Price": "1282293",
        }
    )

    assert result.spec_value == 600.0
    assert result.spec_unit == "mg"


def test_adapter_kr_asy_liquid_uses_parenthetical_concentration_as_quote_unit():
    result = AdapterKR().adapt(
        {
            "KR_Ingredient_Code": "216534ASY",
            "KR_Ingredient_Spec": "3.75g (7.5mg/mL)",
            "KR_Weighted_Average_Price": "29",
        }
    )

    assert result.spec_value == 7.5
    assert result.spec_unit == "mg"
    assert result.is_liquid is True
    assert result.quote_unit == "ML"
    assert result.normalization_strategy == "kr_price_per_ml_active_concentration"
    assert result.quote_category == "KR_ASY_PRICE_PER_ML"
    assert result.comparable_unit == "LCU_PER_MG"
    assert result.comparable_scope == "kr_asy_active_concentration"
    assert "suffix=ASY" in result.pricing_evidence


def test_adapter_kr_suffix_categories_are_kept_separate():
    clq = AdapterKR().adapt(
        {
            "KR_Ingredient_Code": "430000CLQ",
            "KR_Ingredient_Spec": "4mg(0.2mg/mL)",
            "KR_Weighted_Average_Price": "100",
        }
    )
    cos = AdapterKR().adapt(
        {
            "KR_Ingredient_Code": "369100COS",
            "KR_Ingredient_Spec": "0.4g",
            "KR_Weighted_Average_Price": "100",
        }
    )

    assert clq.quote_category == "KR_CLQ_FORM_QUOTE"
    assert clq.comparable_scope == "kr_clq_active_content"
    assert cos.quote_category == "KR_COS_FORM_QUOTE"
    assert cos.comparable_scope == "kr_cos_active_content"


def test_adapter_kr_handles_greek_mu_microgram_unit():
    result = AdapterKR().adapt(
        {
            "KR_Ingredient_Spec": "60.6μg",
            "KR_Weighted_Average_Price": "100",
        }
    )

    assert math.isclose(result.spec_value, 0.0606)
    assert result.spec_unit == "mg"
