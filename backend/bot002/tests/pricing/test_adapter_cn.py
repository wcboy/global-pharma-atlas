import csv
import json
import math
from pathlib import Path

from bot002.pricing.adapter_cn import AdapterCN
from bot002.pricing.normalizer import compute_pricing

FIXTURE = Path(__file__).parent.parent / "fixtures" / "pricing" / "CN_adapted_sample.csv"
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


def test_adapter_cn_parity():
    rows = list(csv.DictReader(FIXTURE.open()))
    assert len(rows) == 30
    ad = AdapterCN()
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


def test_adapter_cn_colon_container_strength_uses_active_amount():
    result = AdapterCN().adapt(
        {
            "CN_strength": "10g:20ug",
            "CN_unit_comparable_price": "38.93",
        }
    )

    assert math.isclose(result.spec_value, 0.02)
    assert result.spec_unit == "mg"


def test_adapter_cn_microgram_per_gram_multiplies_package_weight():
    result = AdapterCN().adapt(
        {
            "CN_strength": "2ug/g,30g",
            "CN_unit_comparable_price": "15.0",
        }
    )

    assert math.isclose(result.spec_value, 0.06)
    assert result.spec_unit == "mg"


def test_adapter_cn_expands_scientific_iu_notation():
    result = AdapterCN().adapt(
        {
            "CN_strength": "450μg(1.8ml:3.6×10E7IU)/支(安瓿)",
            "CN_unit_comparable_price": "189.7",
        }
    )

    assert result.spec_value == 36_000_000.0
    assert result.spec_unit == "u"


def test_adapter_cn_topical_parenthetical_concentration_multiplies_container_weight():
    result = AdapterCN().adapt(
        {
            "CN_strength": "15g(1g:0.5mg)",
            "CN_dosage_form": "乳膏剂",
            "CN_unit_comparable_price": "25.26",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 7.5)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_TOPICAL_ACTIVE_CONTENT"
    assert result.comparable_scope == "cn_topical_active_content_mg"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 3.368)


def test_adapter_cn_topical_percent_container_uses_total_active_amount():
    result = AdapterCN().adapt(
        {
            "CN_strength": "0.05%(15g/支)",
            "CN_dosage_form": "乳膏剂",
            "CN_unit_comparable_price": "25.58",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 7.5)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_TOPICAL_ACTIVE_CONTENT"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 3.4106666666666667)


def test_adapter_cn_topical_percent_comma_container_uses_total_active_amount():
    result = AdapterCN().adapt(
        {
            "CN_strength": "2%,20g/支/盒",
            "CN_dosage_form": "乳膏剂",
            "CN_unit_comparable_price": "20.91",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 400.0)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_TOPICAL_ACTIVE_CONTENT"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.052275)


def test_adapter_cn_topical_percent_each_tube_container_uses_total_active_amount():
    result = AdapterCN().adapt(
        {
            "CN_strength": "5%,每支20克,每盒1支",
            "CN_dosage_form": "乳膏剂",
            "CN_unit_comparable_price": "16.49",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 1000.0)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_TOPICAL_ACTIVE_CONTENT"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.01649)


def test_adapter_cn_topical_container_before_percent_uses_total_active_amount():
    result = AdapterCN().adapt(
        {
            "CN_strength": "15g/支(2%)",
            "CN_dosage_form": "乳膏剂",
            "CN_unit_comparable_price": "7.49",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 300.0)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_TOPICAL_ACTIVE_CONTENT"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.024966666666666667)


def test_adapter_cn_compound_topical_container_before_named_percent_uses_total_active_amount():
    result = AdapterCN().adapt(
        {
            "CN_strength": "7g/支(1%酮康唑;0.05%丙酸氯倍他索)",
            "CN_dosage_form": "软膏剂",
            "CN_unit_comparable_price": "1.483",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 70.0)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_TOPICAL_ACTIVE_CONTENT"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.021185714285714287)


def test_adapter_cn_topical_container_only_is_unresolved_active_content():
    result = AdapterCN().adapt(
        {
            "CN_strength": "10g/支",
            "CN_dosage_form": "乳膏剂",
            "CN_unit_comparable_price": "22.50",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value is None
    assert result.spec_unit is None
    assert result.normalization_strategy == "cn_topical_unresolved_content"
    assert result.quote_category == "CN_TOPICAL_CONTAINER_ONLY_UNRESOLVED"
    assert result.comparable_unit == "UNRESOLVED"
    assert pricing.Unit_Price_Raw is None


def test_adapter_cn_topical_container_only_variants_are_unresolved_active_content():
    for spec in ("每支10g", "复方(10g)", "复方(每瓶7g)"):
        result = AdapterCN().adapt(
            {
                "CN_strength": spec,
                "CN_dosage_form": "乳膏剂",
                "CN_unit_comparable_price": "22.50",
            }
        )
        pricing = compute_pricing(result)

        assert result.spec_value is None
        assert result.spec_unit is None
        assert result.quote_category == "CN_TOPICAL_CONTAINER_ONLY_UNRESOLVED"
        assert result.comparable_unit == "UNRESOLVED"
        assert pricing.Unit_Price_Raw is None


def test_adapter_cn_topical_percent_without_container_is_unresolved():
    result = AdapterCN().adapt(
        {
            "CN_strength": "2%",
            "CN_dosage_form": "乳膏剂",
            "CN_unit_comparable_price": "7.50",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value is None
    assert result.spec_unit is None
    assert result.normalization_strategy == "cn_topical_percent_unresolved_content"
    assert result.quote_category == "CN_TOPICAL_PERCENT_CONTAINER_UNRESOLVED"
    assert result.comparable_unit == "UNRESOLVED"
    assert pricing.Unit_Price_Raw is None


def test_adapter_cn_inhalation_metered_dose_multiplies_spray_count():
    result = AdapterCN().adapt(
        {
            "CN_strength": "64μg/喷,140喷/支",
            "CN_dosage_form": "喷雾剂",
            "CN_unit_comparable_price": "105.0",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 8.96)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_METERED_DOSE_CONTAINER"
    assert result.comparable_scope == "cn_metered_dose_active_content_mg"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 11.71875)


def test_adapter_cn_inhalation_metered_dose_handles_count_before_active():
    result = AdapterCN().adapt(
        {
            "CN_strength": "每瓶200揿,每揿含布地奈德(C25H34O6)0.1mg",
            "CN_dosage_form": "气雾剂",
            "CN_unit_comparable_price": "130.5",
        }
    )

    assert math.isclose(result.spec_value or 0, 20.0)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_METERED_DOSE_CONTAINER"


def test_adapter_cn_metered_dose_ignores_formula_digits_before_decimal_strength():
    result = AdapterCN().adapt(
        {
            "CN_strength": "每瓶200揿,每揿含C13H21NO30.1mg",
            "CN_dosage_form": "气雾剂",
            "CN_unit_comparable_price": "16.3",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 20.0)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_METERED_DOSE_CONTAINER"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.815)


def test_adapter_cn_metered_dose_without_count_is_unresolved():
    result = AdapterCN().adapt(
        {
            "CN_strength": "20μg/揿或21μg/揿",
            "CN_dosage_form": "气雾剂",
            "CN_unit_comparable_price": "49.27",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value is None
    assert result.spec_unit is None
    assert result.normalization_strategy == "cn_metered_dose_unresolved_content"
    assert result.quote_category == "CN_METERED_DOSE_COUNT_UNRESOLVED"
    assert result.comparable_unit == "UNRESOLVED"
    assert pricing.Unit_Price_Raw is None


def test_adapter_cn_inhalation_container_only_is_unresolved():
    result = AdapterCN().adapt(
        {
            "CN_strength": "5ml/瓶",
            "CN_dosage_form": "吸入溶液剂",
            "CN_unit_comparable_price": "16.0",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value is None
    assert result.spec_unit is None
    assert result.normalization_strategy == "cn_inhalation_unresolved_content"
    assert result.quote_category == "CN_INHALATION_CONTAINER_ONLY_UNRESOLVED"
    assert result.comparable_unit == "UNRESOLVED"
    assert pricing.Unit_Price_Raw is None


def test_adapter_cn_oral_liquid_container_only_is_unresolved():
    result = AdapterCN().adapt(
        {
            "CN_strength": "25ml/瓶",
            "CN_dosage_form": "口服混悬剂",
            "CN_unit_comparable_price": "4.5525",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value is None
    assert result.spec_unit is None
    assert result.normalization_strategy == "cn_oral_liquid_unresolved_content"
    assert result.quote_category == "CN_ORAL_LIQUID_CONTAINER_ONLY_UNRESOLVED"
    assert result.comparable_unit == "UNRESOLVED"
    assert pricing.Unit_Price_Raw is None


def test_adapter_cn_oral_liquid_percent_container_uses_total_active_amount():
    result = AdapterCN().adapt(
        {
            "CN_strength": "2%(每瓶100毫升)",
            "CN_dosage_form": "口服混悬剂",
            "CN_unit_comparable_price": "13.16",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 2000.0)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_ORAL_LIQUID_PERCENT_CONTAINER"
    assert result.comparable_scope == "cn_oral_liquid_active_content_mg"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.00658)


def test_adapter_cn_external_liquid_percent_container_uses_total_active_amount():
    result = AdapterCN().adapt(
        {
            "CN_strength": "2%(50ml/瓶)",
            "CN_dosage_form": "洗剂",
            "CN_unit_comparable_price": "25.11",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 1000.0)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_EXTERNAL_LIQUID_PERCENT_CONTAINER"
    assert result.comparable_scope == "cn_external_liquid_active_content_mg"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.02511)


def test_adapter_cn_compound_topical_uses_named_active_mass_over_potency_tail():
    result = AdapterCN().adapt(
        {
            "generic_name_cn": "复方酮康唑乳膏",
            "CN_strength": "10g:酮康唑0.1g、丙酸氯倍他索2.5mg、硫酸新霉素5万单位",
            "CN_dosage_form": "乳膏剂",
            "CN_unit_comparable_price": "3.8",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 100.0)
    assert result.spec_unit == "mg"
    assert result.quote_category == "CN_TOPICAL_ACTIVE_CONTENT"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.038)


def test_adapter_cn_oral_solid_guards_implausible_ratio_divided_unit_price():
    result = AdapterCN().adapt(
        {
            "generic_name_cn": "马来酸氯苯那敏片",
            "CN_strength": "4mg",
            "CN_dosage_form": "片剂",
            "CN_conversion_ratio": "1000",
            "CN_listing_price": "0.24",
            "CN_unit_comparable_price": "0.00024",
        }
    )
    pricing = compute_pricing(result)

    assert result.price_raw == 0.24
    assert result.price_source == "CN_listing_price_ratio_guard"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.06)
