import csv
import json
import math
from pathlib import Path

from bot002.pricing.adapter_tw import AdapterTW
from bot002.pricing.normalizer import DDDInfo, compute_pricing

FIXTURE = Path(__file__).parent.parent / "fixtures" / "pricing" / "TW_adapted_sample.csv"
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


def test_adapter_tw_parity():
    rows = list(csv.DictReader(FIXTURE.open()))
    assert len(rows) == 30
    ad = AdapterTW()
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


def test_adapter_tw_nulls_legacy_sentinel_price():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "FLUOROMETHOLONE 1 MG/ML",
            "TW_Reimbursement_Price": "55555.55",
        }
    )

    assert result.price_raw is None
    assert "TW_SENTINEL_PRICE" in result.warnings


def test_adapter_tw_multiplies_mg_per_ml_by_strength_volume():
    ad = AdapterTW()

    result = ad.adapt(
        {
            "TW_Ingredient": "Atezolizumab 60 MG/ML",
            "TW_Strength": "20.0",
            "TW_Unit": "ML",
            "TW_Reimbursement_Price": "132450",
        }
    )
    pricing = compute_pricing(result, DDDInfo(ddd_value=57.1, ddd_uom="mg", ddd_route="P"))

    assert result.spec_value == 1200.0
    assert result.spec_unit == "mg"
    assert result.is_liquid is True
    assert result.pack_size == 1.0
    assert result.spec_source == "TW_Ingredient_x_TW_Strength"
    assert math.isclose(pricing.Unit_Price_Raw, 110.375)
    assert math.isclose(pricing.Price_Per_DDD, 6302.4125)


def test_adapter_tw_handles_subcutaneous_mg_per_ml_volume():
    ad = AdapterTW()

    result = ad.adapt(
        {
            "TW_Ingredient": "Atezolizumab 125 MG/ML",
            "TW_Strength": "15.0",
            "TW_Unit": "ML",
            "TW_Reimbursement_Price": "83258",
        }
    )
    pricing = compute_pricing(result, DDDInfo(ddd_value=57.1, ddd_uom="mg", ddd_route="P"))

    assert result.spec_value == 1875.0
    assert result.spec_unit == "mg"
    assert result.is_liquid is True
    assert result.spec_source == "TW_Ingredient_x_TW_Strength"
    assert math.isclose(pricing.Unit_Price_Raw, 44.40426666666667)


def test_adapter_tw_uses_mass_strength_when_concentration_container_is_mass_total():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "ZIPRASIDONE 20 MG/ML",
            "TW_Strength": "30.0",
            "TW_Unit": "MG",
            "TW_Dosage_Form": "乾粉注射劑",
            "TW_Drug_Name_EN": "GEODON FOR INJECTION",
            "TW_Classification_Group": "ZIPRASIDONE , 注射劑 , 30.00 MG",
            "TW_Reimbursement_Price": "511.00",
        }
    )

    assert result.spec_value == 30.0
    assert result.spec_unit == "mg"
    assert result.is_liquid is False
    assert result.spec_source == "TW_Strength"


def test_adapter_tw_keeps_simple_mg_specs_on_ingredient():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "OLANZAPINE 10 MG",
            "TW_Strength": "28.0",
            "TW_Unit": "TAB",
            "TW_Reimbursement_Price": "20.0",
        }
    )

    assert result.spec_value == 10.0
    assert result.spec_unit == "mg"
    assert result.is_liquid is False
    assert result.spec_source == "TW_Ingredient"


def test_adapter_tw_handles_concentration_denominator_volume():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "Example Oral Solution 50 MG/5ML",
            "TW_Strength": "100.0",
            "TW_Unit": "ML",
            "TW_Reimbursement_Price": "250.0",
        }
    )

    assert result.spec_value == 1000.0
    assert result.spec_unit == "mg"
    assert result.is_liquid is True
    assert result.spec_source == "TW_Ingredient_x_TW_Strength"


def test_adapter_tw_uses_concentration_for_low_price_oral_liquid_quote():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "LOPERAMIDE HCL .2 MG/ML",
            "TW_Strength": "3.8",
            "TW_Unit": "L (LITER)",
            "TW_Dosage_Form": "糖漿劑",
            "TW_Reimbursement_Price": "0.90",
        }
    )

    assert result.spec_value == 0.2
    assert result.spec_unit == "mg"
    assert result.is_liquid is True
    assert result.quote_unit == "ML"
    assert result.normalization_strategy == "tw_price_per_ml_active_concentration"


def test_adapter_tw_infers_missing_per_ml_for_oral_liquid_container_quote():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "LOPERAMIDE HCL .2 MG",
            "TW_Strength": "120.0",
            "TW_Unit": "ML",
            "TW_Dosage_Form": "糖漿劑",
            "TW_Reimbursement_Price": "59.0",
        }
    )

    assert result.spec_value == 24.0
    assert result.spec_unit == "mg"
    assert result.is_liquid is True
    assert result.quote_unit == "pack"


def test_adapter_tw_multiplies_mg_per_gram_by_weight_container():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "CHLORAMPHENICOL (PALMITATE) 250 MG/GM",
            "TW_Strength": "1.0",
            "TW_Unit": "KG",
            "TW_Reimbursement_Price": "1900.0",
        }
    )

    assert result.spec_value == 250000.0
    assert result.spec_unit == "mg"
    assert result.is_liquid is False
    assert result.spec_source == "TW_Ingredient_x_TW_Strength"


def test_adapter_tw_uses_per_gram_quote_for_low_price_kg_granules():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "METOCLOPRAMIDE HCL 10 MG/GM",
            "TW_Strength": "1.0",
            "TW_Unit": "KG",
            "TW_Dosage_Form": "內服顆粒劑",
            "TW_Reimbursement_Price": "0.30",
        }
    )

    assert result.spec_value == 10.0
    assert result.spec_unit == "mg"
    assert result.quote_unit == "GM"
    assert result.normalization_strategy == "tw_price_per_g_active_concentration"


def test_adapter_tw_leaves_mass_per_volume_unresolved_when_container_is_weight():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "AMOXYCILLIN (TRIHYDRATE) 25 MG/ML",
            "TW_Strength": "1.0",
            "TW_Unit": "KG",
            "TW_Reimbursement_Price": "1625.0",
        }
    )

    assert result.spec_value is None
    assert result.spec_unit is None


def test_adapter_tw_converts_microgram_per_ml_to_mg_total_content():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "PROCATEROL HYDROCHLORIDE HEMIHYDRATE 5 MCG/ML",
            "TW_Strength": "60.0",
            "TW_Unit": "ML",
            "TW_Reimbursement_Price": "100.0",
        }
    )

    assert math.isclose(result.spec_value, 0.3)
    assert result.spec_unit == "mg"
    assert result.is_liquid is True
    assert result.spec_source == "TW_Ingredient_x_TW_Strength"


def test_adapter_tw_normalizes_liter_and_microliter_container_units():
    ad = AdapterTW()

    liter = ad.adapt(
        {
            "TW_Ingredient": "SODIUM CHLORIDE 9 MG/ML",
            "TW_Strength": "1.0",
            "TW_Unit": "L (LITER)",
            "TW_Reimbursement_Price": "100.0",
        }
    )
    microliter = ad.adapt(
        {
            "TW_Ingredient": "OPHTHALMIC AGENT 2 MG/ML",
            "TW_Strength": "800.0",
            "TW_Unit": "MCL",
            "TW_Reimbursement_Price": "100.0",
        }
    )

    assert liter.spec_value == 9000.0
    assert liter.spec_source == "TW_Ingredient_x_TW_Strength"
    assert math.isclose(microliter.spec_value, 1.6)
    assert microliter.spec_source == "TW_Ingredient_x_TW_Strength"


def test_adapter_tw_sums_multiple_mass_per_volume_components():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "ALANINE L- 4.3 MG/ML+PROLINE L- 9.71 MG/ML",
            "TW_Strength": "5.0",
            "TW_Unit": "L (LITER)",
            "TW_Reimbursement_Price": "1000.0",
        }
    )

    assert math.isclose(result.spec_value, 70050.0)
    assert result.spec_unit == "mg"
    assert result.is_liquid is True
    assert result.spec_source == "TW_Ingredient_x_TW_Strength"


def test_adapter_tw_multiplies_miu_per_ml_by_container_volume():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "PENICILLIN G BENZATHINE .6MIU/ML",
            "TW_Strength": "4.0",
            "TW_Unit": "ML",
            "TW_Reimbursement_Price": "949.0",
        }
    )

    assert result.spec_value == 2_400_000.0
    assert result.spec_unit == "u"
    assert result.is_liquid is True
    assert result.spec_source == "TW_Ingredient_x_TW_Strength"


def test_adapter_tw_uses_authoritative_mu_strength_for_potency_mix():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": (
                "PENICILLIN G BENZATHINE 600000 U (UNIT)+"
                "PENICILLIN G POTASSIUM 300000 U (UNIT)+"
                "PENICILLIN G PROCAINE 300000 U (UNIT)"
            ),
            "TW_Strength": "1.2",
            "TW_Unit": "MU",
            "TW_Reimbursement_Price": "32.0",
        }
    )

    assert result.spec_value == 1_200_000.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Strength"


def test_adapter_tw_uses_product_name_potency_when_structured_unit_is_iu():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "STREPTOKINASE",
            "TW_Strength": "1.5",
            "TW_Unit": "IU",
            "TW_Drug_Name_EN": "KABIKINASE POWDER FOR INFUSION 1500000IU",
            "TW_Drug_Name_ZH": "克栓涷晶注射劑一百五拾萬國際單位",
            "TW_Reimbursement_Price": "7675.00",
        }
    )

    assert result.spec_value == 1_500_000.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Drug_Name"


def test_adapter_tw_handles_comma_separated_iu_in_product_name():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "",
            "TW_Strength": "",
            "TW_Unit": "",
            "TW_Drug_Name_EN": "PENICILLIN G SODIUM INJECTION 10,000,000 I.U.",
            "TW_Reimbursement_Price": "48.00",
        }
    )

    assert result.spec_value == 10_000_000.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Drug_Name"


def test_adapter_tw_leaves_small_plain_unit_strength_unresolved_without_name_potency():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "",
            "TW_Strength": "1.0",
            "TW_Unit": "U (UNIT)",
            "TW_Drug_Name_EN": 'PENICILLIN G SODIUM INJECTION "Y.F."',
            "TW_Reimbursement_Price": "8.50",
        }
    )

    assert result.spec_value is None
    assert result.spec_unit is None


def test_adapter_tw_uses_structured_kiu_before_concentration_potency():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "FACTOR VIII 100 IU/ML",
            "TW_Strength": "1.0",
            "TW_Unit": "KIU",
            "TW_Drug_Name_EN": "KOGENATE (ANTIHEMOPHILIC FACTOR RECOMBINANT)",
            "TW_Reimbursement_Price": "27452.00",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 1000.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Strength"
    assert result.quote_category == "TW_FACTOR_VIII_POTENCY"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 27.452)


def test_adapter_tw_uses_structured_hundreds_iu_before_iu_per_ml_label():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "FACTOR VIII 100 IU/ML",
            "TW_Strength": "500.0",
            "TW_Unit": "IU",
            "TW_Drug_Name_EN": "MONOCLATE-P 100 IU/ML",
            "TW_Reimbursement_Price": "10755.00",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 500.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Strength"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 21.51)


def test_adapter_tw_uses_structured_kiu_for_insulin_total_units():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "INSULIN HUMAN 100 IU/ML",
            "TW_Strength": "1.0",
            "TW_Unit": "KIU",
            "TW_Drug_Name_EN": "HUMULIN 70/30 100 IU/ML",
            "TW_Reimbursement_Price": "384.00",
        }
    )

    assert result.spec_value == 1000.0
    assert result.spec_unit == "u"
    assert result.quote_category == "TW_BIOLOGIC_POTENCY"


def test_adapter_tw_prefers_hepatitis_b_immunoglobulin_iu_over_total_protein_mg():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "HUMAN PLASMA PROTEIN THEREOF IMMUNOGLOBULIN G≧96％ W 150 MG/ML",
            "TW_Strength": "1.0",
            "TW_Unit": "ML",
            "TW_Drug_Name_EN": "Zutectra 500IU solution for injection in pre-filled syringes",
            "TW_Reimbursement_Price": "11571.00",
        }
    )

    assert result.spec_value == 500.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Drug_Name"
    assert result.quote_category == "TW_BIOLOGIC_POTENCY"


def test_adapter_tw_hepatitis_b_immunoglobulin_multiplies_anti_hbs_per_ml():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "ANTI-HBS CONTENT 50 IU/ML",
            "TW_Strength": "10.0",
            "TW_Unit": "ML",
            "TW_Drug_Name_EN": "HEPATECT CP INJECTION",
            "TW_Reimbursement_Price": "18783.00",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 500.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Ingredient_x_TW_Strength"
    assert result.quote_category == "TW_BIOLOGIC_POTENCY"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 37.566)


def test_adapter_tw_hepatitis_b_immunoglobulin_ingredient_iu_overrides_placeholder_unit():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "ANTIHEPATITIS B IMMUNOGLOBULIN HUMAN 200 IU",
            "TW_Strength": "1.0",
            "TW_Unit": "IU",
            "TW_Drug_Name_EN": "HEBSBULIN",
            "TW_Reimbursement_Price": "14.20",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 200.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Ingredient"
    assert result.quote_category == "TW_BIOLOGIC_POTENCY"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.071)


def test_adapter_tw_hepatitis_b_immunoglobulin_protein_mass_without_iu_is_unresolved():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "HUMAN PLASMA PROTEIN THEREOF IMMUNOGLOBULIN G≧96％ W 50 MG/ML",
            "TW_Strength": "10.0",
            "TW_Unit": "ML",
            "TW_Drug_Name_EN": "HEPATECT CP INJECTION",
            "TW_Classification_Group": "HEPATITIS B IMMUNE GLOBULIN , 注射劑 , 10.00 ML",
            "TW_Reimbursement_Price": "18783.00",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 500.0
    assert result.spec_unit == "mg"
    assert result.normalization_strategy == "tw_hbig_protein_mg_unresolved_content"
    assert result.quote_category == "TW_HBIG_PROTEIN_MASS_UNRESOLVED"
    assert pricing.Unit_Price_Raw is None


def test_adapter_tw_probiotic_billion_count_uses_count_proxy():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "LACTIC ACID BACTERIA 450 BILLION",
            "TW_Strength": "450.0",
            "TW_Unit": "BILLION",
            "TW_Drug_Name_EN": "VSL#3 450 BILLION BACTERIA/PACKET",
            "TW_Classification_Group": "LACTIC ACID BACTERIA, 口服液劑 , 450 BILLION",
            "TW_Reimbursement_Price": "180.0",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 450.0
    assert result.spec_unit == "cfu_billion"
    assert result.spec_source == "TW_Ingredient"
    assert result.quote_category == "TW_PROBIOTIC_COUNT"
    assert result.comparable_unit == "LCU_PER_BILLION_CFU_PROXY"
    assert result.comparable_scope == "tw_probiotic_billion_cfu_proxy"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.4)


def test_adapter_tw_probiotic_mass_without_count_is_unresolved():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "LACTOBACILLI 10000 MG",
            "TW_Drug_Name_EN": "BIO-LACS TABLETS",
            "TW_Classification_Group": "LACTIC ACID BACTERIA , 一般錠劑膠囊劑 , 10000.00 MG",
            "TW_Reimbursement_Price": "0.15",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 10000.0
    assert result.spec_unit == "mg"
    assert result.normalization_strategy == "tw_probiotic_mass_unresolved_content"
    assert result.quote_category == "TW_PROBIOTIC_MASS_UNRESOLVED"
    assert pricing.Unit_Price_Raw is None


def test_adapter_tw_botox_uses_source_unit_quote_when_strength_is_one_unit():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "BOTULINUM TOXIN TYPE A 100 U (UNIT)",
            "TW_Strength": "1.0",
            "TW_Unit": "U (UNIT)",
            "TW_Drug_Name_EN": "BOTOX (BOTULINUM TOXIN TYPE A) PURIFIED NEUROTOXIN COMPLEX",
            "TW_Classification_Group": "BOTULINUM TOXIN TYPE A , 注射劑 , 1.00 , IU",
            "TW_Reimbursement_Price": "82.0",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 1.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Strength"
    assert result.quote_category == "TW_BOTULINUM_BOTOX_UNIT"
    assert result.comparable_scope == "tw_botulinum_botox_unit"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 82.0)


def test_adapter_tw_dysport_uses_product_specific_unit_scope():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "BOTULINUM TOXIN TYPE A 500 U (UNIT)",
            "TW_Strength": "1.0",
            "TW_Unit": "U (UNIT)",
            "TW_Drug_Name_EN": "DYSPORT INJECTION 500UNITS",
            "TW_Classification_Group": "BOTULINUM TOXIN TYPE A-DYSPORT , 注射劑 , 1.00 , U",
            "TW_Reimbursement_Price": "23.1",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 1.0
    assert result.spec_unit == "u"
    assert result.quote_category == "TW_BOTULINUM_DYSPORT_UNIT"
    assert result.comparable_scope == "tw_botulinum_dysport_unit"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 23.1)


def test_adapter_tw_hydroxocobalamin_uses_product_name_mcg_when_ingredient_says_500mg():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "HYDROXOCOBALAMIN 500 MG",
            "TW_Drug_Name_EN": 'VITAMIN B12 S.C. TABLETS 500MCG "CHINTENG"',
            "TW_Dosage_Form": "糖衣錠",
            "TW_Reimbursement_Price": "1.20",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 0.5)
    assert result.spec_unit == "mg"
    assert result.spec_source == "TW_Drug_Name"
    assert result.quote_category == "TW_HYDROXOCOBALAMIN_ACTIVE_CONTENT"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 2.4)


def test_adapter_tw_hydroxocobalamin_uses_classification_mcg_when_name_lacks_strength():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "HYDROXOCOBALAMIN 500 MG",
            "TW_Drug_Name_EN": 'VITAMIN B12 S.C. TABLETS "CHINTENG"',
            "TW_Classification_Group": "VITAMINE B12 (=HYDROXOCOBALAMIN) , 一般錠劑膠囊劑 , 500.00 MCG",
            "TW_Dosage_Form": "糖衣錠",
            "TW_Reimbursement_Price": "1.20",
        }
    )
    pricing = compute_pricing(result)

    assert math.isclose(result.spec_value or 0, 0.5)
    assert result.spec_unit == "mg"
    assert result.spec_source == "TW_Classification_Group"
    assert result.quote_category == "TW_HYDROXOCOBALAMIN_ACTIVE_CONTENT"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 2.4)


def test_adapter_tw_factor_viii_one_iu_reimbursement_is_per_iu_quote():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "antihemophilic Factor (Recombinant), Fc Fusion Protein) 1000 IU/ML",
            "TW_Strength": "1.0",
            "TW_Unit": "IU",
            "TW_Drug_Name_EN": "Eloctate Powder for Injection 3000IU",
            "TW_Classification_Group": "FACTOR VIII (基因型) Fc Fusion Protein , 注射劑 , 1 IU",
            "TW_Reimbursement_Price": "21.40",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 1.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Strength"
    assert result.quote_category == "TW_FACTOR_VIII_POTENCY"
    assert result.comparable_scope == "tw_factor_viii_potency_iu"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 21.4)


def test_adapter_tw_asparaginase_mu_with_kiu_evidence_is_thousand_units():
    result = AdapterTW().adapt(
        {
            "TW_Ingredient": "L-ASPARAGINASE 5000 KU (KALLIK",
            "TW_Strength": "5.0",
            "TW_Unit": "MU",
            "TW_Drug_Name_EN": "LEUNASE INJECTION (5,000 K.U.)",
            "TW_Classification_Group": "ASPARAGINASE , 注射劑 , 5.00 , KIU",
            "TW_Reimbursement_Price": "457.00",
        }
    )
    pricing = compute_pricing(result)

    assert result.spec_value == 5000.0
    assert result.spec_unit == "u"
    assert result.spec_source == "TW_Strength"
    assert result.quote_category == "TW_ASPARAGINASE_KU_POTENCY"
    assert result.comparable_scope == "tw_asparaginase_ku_potency"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 0.0914)
