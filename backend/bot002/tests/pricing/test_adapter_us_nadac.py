import math

from bot002.pricing.adapter_us_nadac import AdapterUSNADAC
from bot002.pricing.normalizer import compute_pricing


def test_us_nadac_records_pricing_unit_and_strategy() -> None:
    adapter = AdapterUSNADAC()

    result = adapter.adapt(
        {
            "US_nadac_per_unit": "12.34",
            "US_pricing_unit": "ML",
            "US_strength": "0.75 MG/0.5 ML",
        }
    )

    assert result.quote_unit == "ML"
    assert result.normalization_strategy == "nadac_per_pricing_unit_active_content"
    assert result.quote_category == "US_NADAC_ML"
    assert result.comparable_unit == "LCU_PER_MG"
    assert result.comparable_scope == "us_nadac_pricing_unit_active_content"
    assert result.spec_unit == "mg"
    assert math.isclose(result.spec_value or 0, 1.5)

    pricing = compute_pricing(result)
    assert pricing.Quote_Unit == "ML"
    assert pricing.Normalization_Strategy == "nadac_per_pricing_unit_active_content"
    assert math.isclose(pricing.Unit_Price_Raw or 0, 12.34 / 1.5)


def test_us_nadac_each_unit_keeps_simple_strength_as_each_content() -> None:
    result = AdapterUSNADAC().adapt(
        {
            "US_nadac_per_unit": "2.50",
            "US_pricing_unit": "EA",
            "US_strength": "100 MG",
        }
    )

    assert result.quote_unit == "EA"
    assert result.normalization_strategy == "nadac_per_pricing_unit_active_content"
    assert result.spec_value == 100.0
