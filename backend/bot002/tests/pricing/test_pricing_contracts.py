def test_import_surface():
    """All 4 modules + their key exports are importable."""
    from bot002.pricing import classifiers
    from bot002.pricing.common import SpecResult as SR2
    from bot002.pricing.common import parse_spec
    from bot002.pricing.normalizer import DDDInfo, build_ddd_lookup, convert_ddd_to_spec_unit
    from bot002.pricing.spec_parser import SpecResult, parse_specification

    # common.SpecResult is the same object as spec_parser.SpecResult
    assert SR2 is SpecResult
    # common.parse_spec is spec_parser.parse_specification
    assert parse_spec is parse_specification
    assert DDDInfo is not None
    assert build_ddd_lookup is not None
    assert convert_ddd_to_spec_unit is not None
    assert classifiers is not None


def test_spec_parser_simple():
    """Pattern C: '250mg' -> value=250, unit='mg'."""
    from bot002.pricing.spec_parser import parse_specification

    r = parse_specification("250mg")
    assert r.value == 250.0
    assert r.unit == "mg"


def test_spec_parser_keeps_leading_dot_decimal():
    from bot002.pricing.spec_parser import parse_specification

    r = parse_specification("LOPERAMIDE HCL .2 MG")

    assert r.value == 0.2
    assert r.unit == "mg"
    assert r.method == "PatternC"


def test_spec_parser_percent():
    """Pattern D: '0.9%' -> value=0.9, unit='%'."""
    from bot002.pricing.spec_parser import parse_specification

    r = parse_specification("0.9%")
    assert r.value == 0.9
    assert r.unit == "%"


def test_spec_parser_liquid_concentration():
    """Pattern B: '25mg/mL' -> value=25, unit='mg', liquid context."""
    from bot002.pricing.spec_parser import parse_specification

    r = parse_specification("25mg/mL")
    assert r.value == 25.0
    assert r.unit == "mg"


def test_spec_parser_expands_cn_scientific_potency_notation():
    from bot002.pricing.spec_parser import parse_specification

    r = parse_specification("450μg(1.8ml:3.6×10E7IU)/支(安瓿)", country="CN")

    assert r.value == 36_000_000.0
    assert r.unit == "u"


def test_spec_parser_expands_decimal_cn_wan_potency_notation():
    from bot002.pricing.spec_parser import parse_specification

    r = parse_specification("0.125g(12.5万单位)", country="CN")

    assert r.value == 125_000.0
    assert r.unit == "u"


def test_convert_ddd_basic():
    """DDD g->mg: 0.5g DDD in mg spec = 500mg."""
    from bot002.pricing.normalizer import convert_ddd_to_spec_unit

    assert convert_ddd_to_spec_unit(0.5, "g", "mg") == 500.0
    assert convert_ddd_to_spec_unit(10.0, "mg", "mg") == 10.0


def test_convert_ddd_incompatible():
    """Unknown DDD_UOM ('tablet') returns None."""
    from bot002.pricing.normalizer import convert_ddd_to_spec_unit

    assert convert_ddd_to_spec_unit(1.0, "tablet", "mg") is None


def test_price_per_ddd_requires_matching_route_group():
    from bot002.pricing.adapter_base import AdapterResult
    from bot002.pricing.normalizer import DDDInfo, compute_pricing

    adapter_result = AdapterResult(
        price_raw=10.0,
        price_source="test_price",
        price_semantics="test",
        spec_value=5.0,
        spec_unit="mg",
        spec_source="test_spec",
        is_liquid=False,
        pack_size=1.0,
        currency="TST",
        quote_unit="pack",
        normalization_strategy="price_per_active_content",
        quote_category="ACTIVE_CONTENT",
        comparable_unit="LCU_PER_MG",
        comparable_scope="active_content_mg",
        country_pipeline="test",
        pricing_evidence="test",
    )

    oral_ddd = DDDInfo(ddd_value=2.5, ddd_uom="mg", ddd_route="O")

    assert compute_pricing(adapter_result, oral_ddd, route_group="Oral").Price_Per_DDD == 5.0
    assert compute_pricing(adapter_result, oral_ddd, route_group="Parenteral").Price_Per_DDD is None


def test_price_per_ddd_allows_matching_inhalation_route_only():
    from bot002.pricing.adapter_base import AdapterResult
    from bot002.pricing.normalizer import DDDInfo, compute_pricing

    adapter_result = AdapterResult(
        price_raw=12.0,
        price_source="test_price",
        price_semantics="test",
        spec_value=2.0,
        spec_unit="mg",
        spec_source="test_spec",
        is_liquid=False,
        pack_size=1.0,
        currency="TST",
        quote_unit="pack",
        normalization_strategy="price_per_active_content",
        quote_category="ACTIVE_CONTENT",
        comparable_unit="LCU_PER_MG",
        comparable_scope="active_content_mg",
        country_pipeline="test",
        pricing_evidence="test",
    )
    inhaled_ddd = DDDInfo(ddd_value=1.0, ddd_uom="mg", ddd_route="Inhal.aerosol")

    assert (
        compute_pricing(adapter_result, inhaled_ddd, route_group="Inhalation").Price_Per_DDD == 6.0
    )
    assert compute_pricing(adapter_result, inhaled_ddd, route_group="Oral").Price_Per_DDD is None


def test_pricing_pipeline_passes_classifier_route_to_ddd_gate():
    from bot002.mcp.tools.pricing import _process_row
    from bot002.pricing.adapter_base import AdapterResult
    from bot002.pricing.normalizer import DDDInfo

    class FixedAdapter:
        def adapt(self, row):
            return AdapterResult(
                price_raw=10.0,
                price_source="test_price",
                price_semantics="test",
                spec_value=5.0,
                spec_unit="mg",
                spec_source="test_spec",
                is_liquid=False,
                pack_size=1.0,
                currency="TST",
                quote_unit="pack",
                normalization_strategy="price_per_active_content",
                quote_category="ACTIVE_CONTENT",
                comparable_unit="LCU_PER_MG",
                comparable_scope="active_content_mg",
                country_pipeline="test",
                pricing_evidence="test",
            )

    row = {
        "Drug_ID": "Drug_oral_ddd",
        "FR_Dosage_Specification": "10 MG SOL INJ FL",
        "Match_Type": "ATC_Exact",
        "Confidence": "1.0",
        "Matched_Name": "example",
        "Conflict_Flag": "",
    }
    ddd_lookup = {"Drug_oral_ddd": DDDInfo(ddd_value=2.5, ddd_uom="mg", ddd_route="O")}

    result = _process_row(row, FixedAdapter(), ddd_lookup, "FR")

    assert result["Route_Group"] == "Parenteral"
    assert result["Price_Per_DDD"] is None


def test_classifier_dispatch_exists():
    """classifiers module exposes the per-country classifier functions.

    Note: previously this test counted any public ``callable`` in
    ``dir(classifiers)`` and asserted >= 5. That implicitly relied on stale
    imports (e.g. ``Optional`` from typing) staying around as "public
    callables" — which the T3.1 ruff pyupgrade rule legitimately removes
    when migrating to PEP 604 union syntax. The check is now anchored to
    the actual classifier entry points the module is expected to expose.
    """
    from bot002.pricing import classifiers

    # The module's public API: the top-level dispatcher + the result helper.
    # Per-country `_classify_xx` functions are private (leading underscore)
    # so we don't pin those names here.
    assert callable(classifiers.classify_dosage_form), (
        "classifiers.classify_dosage_form must exist and be callable"
    )
    assert callable(classifiers.result_to_dict), (
        "classifiers.result_to_dict must exist and be callable"
    )
    assert hasattr(classifiers, "DosageFormResult"), (
        "classifiers.DosageFormResult dataclass must be re-exported"
    )


def test_classify_dosage_form_handles_nan_values():
    """All per-country classifiers must tolerate NaN (float) input cells —
    a real-world CSV frequently has NaN where the dosage text column is
    empty. `row.get(col, "")` returns NaN (not "") when the key exists,
    so naive `.strip()` crashes. Every country must survive a NaN cell."""
    import math

    from bot002.pricing.classifiers import classify_dosage_form

    nan_row_templates = {
        "CN": {"CN_dosage_form": math.nan},
        "TW": {"TW_Dosage_Form": math.nan},
        "DE": {"DE_dosage_form": math.nan},
        "FR": {"FR_Dosage_Specification": math.nan},
        "IT": {"IT_Name_and_Package": math.nan},
        "JP": {"original_drug_name": math.nan},
        "UK": {"original_drug_name": math.nan},
        "AU": {"original_drug_name": math.nan},
        "US": {"original_drug_name": math.nan},
        "KR": {},
    }
    for country, row in nan_row_templates.items():
        result = classify_dosage_form(row, country)
        assert result is not None, f"{country}: classifier returned None"
        assert result.Dosage_Form_Std == "OTHER", (
            f"{country}: expected OTHER for NaN input, got {result}"
        )


def test_classify_kr_uses_ingredient_code_suffixes():
    from bot002.pricing.classifiers import classify_dosage_form

    assert classify_dosage_form({"KR_Ingredient_Code": "123456ATB"}, "KR").Dosage_Form_Std == "TAB"
    assert (
        classify_dosage_form({"KR_Ingredient_Code": "123456BIJ"}, "KR").Route_Group == "Parenteral"
    )
    assert classify_dosage_form({"KR_Ingredient_Code": "123456COM"}, "KR").Route_Group == "Topical"
    assert classify_dosage_form({"KR_Ingredient_Code": "123456ASY"}, "KR").Route_Group == "Oral"


def test_classify_us_nadac_uses_product_name_and_pricing_unit():
    from bot002.pricing.classifiers import classify_dosage_form

    cases = [
        ({"original_drug_name": "BRIELLYN TABLET", "US_pricing_unit": "EA"}, "TAB", "Oral"),
        (
            {"original_drug_name": "HUMALOG MIX 75-25 VIAL", "US_pricing_unit": "ML"},
            "INJ",
            "Parenteral",
        ),
        (
            {"original_drug_name": "ALBUTEROL HFA INHALER", "US_pricing_unit": "EA"},
            "INH",
            "Inhalation",
        ),
        ({"original_drug_name": "ESTRADIOL PATCH", "US_pricing_unit": "EA"}, "PATCH", "Topical"),
        ({"original_drug_name": "CLOTRIMAZOLE CREAM", "US_pricing_unit": "GM"}, "CRE", "Topical"),
        (
            {
                "original_drug_name": "AMOXICILLIN 250 MG/5 ML SUSPENSION",
                "US_pricing_unit": "ML",
            },
            "SOL",
            "Oral",
        ),
    ]
    for row, expected_form, expected_route in cases:
        result = classify_dosage_form(row, "US_NADAC")
        assert result.Dosage_Form_Std == expected_form
        assert result.Route_Group == expected_route


def test_ddd_lookup_empty_csv(tmp_path):
    """build_ddd_lookup handles an empty CSV (just headers) without crashing."""
    import csv

    from bot002.pricing.normalizer import build_ddd_lookup

    p = tmp_path / "empty.csv"
    with open(p, "w", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Drug_ID", "ddd", "ddd_uom", "ddd_route"])
    result = build_ddd_lookup(p)
    assert result == {}
