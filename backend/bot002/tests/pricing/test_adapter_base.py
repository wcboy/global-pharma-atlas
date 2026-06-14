import pytest

from bot002.pricing.adapter_base import AdapterResult, BaseAdapter, safe_float
from bot002.pricing.spec_parser import parse_specification


def test_import_surface():
    """BaseAdapter is abstract; safe_float and AdapterResult are concrete."""
    assert isinstance(BaseAdapter, type)
    assert hasattr(BaseAdapter, "adapt")  # template method
    assert hasattr(BaseAdapter, "extract_price")  # abstract
    assert callable(safe_float)
    # dataclass check: AdapterResult has the contract fields
    fields = {f.name for f in AdapterResult.__dataclass_fields__.values()}
    expected = {
        "price_raw",
        "price_source",
        "price_semantics",
        "spec_value",
        "spec_unit",
        "spec_source",
        "is_liquid",
        "pack_size",
        "currency",
        "quote_unit",
        "normalization_strategy",
        "quote_category",
        "comparable_unit",
        "comparable_scope",
        "country_pipeline",
        "pricing_evidence",
        "warnings",
    }
    assert expected <= fields, f"Missing fields: {expected - fields}"


def test_safe_float_core():
    """String/NaN/None/comma handling."""
    assert safe_float("1,234.56") == 1234.56
    assert safe_float(" 42 ") == 42.0
    assert safe_float(None) is None
    assert safe_float(float("nan")) is None
    assert safe_float("") is None
    assert safe_float("n/a") is None
    assert safe_float("-") is None
    assert safe_float(99) == 99.0
    assert safe_float("bad") is None
    assert safe_float("bad", default=0.0) == 0.0


def test_safe_float_em_dash():
    """Em-dash '—' is recognised as null marker."""
    assert safe_float("—") is None


def test_base_adapter_cannot_instantiate():
    """BaseAdapter is abstract — direct instantiation must fail."""
    with pytest.raises(TypeError):
        BaseAdapter()


def test_adapt_template_method():
    """Concrete subclass with minimal overrides — adapt() assembles correctly."""

    class DummyAdapter(BaseAdapter):
        COUNTRY = "XX"
        CURRENCY = "XXD"
        VERSION = "1.0.0"

        def extract_price(self, row):
            return safe_float(row.get("price")), "price"

        def extract_spec(self, row):
            return parse_specification(row.get("spec", ""))

        def extract_pack_size(self, row):
            return safe_float(row.get("pack"), default=1.0)

        @classmethod
        def price_semantics_doc(cls):
            return "Dummy per-pack price in local currency."

    a = DummyAdapter()
    out = a.adapt({"price": "12.50", "spec": "250mg", "pack": 10})
    assert out.price_raw == 12.5
    assert out.price_source == "price"
    assert out.currency == "XXD"
    assert out.spec_value == 250.0
    assert out.spec_unit == "mg"
    assert out.pack_size == 10.0
    assert out.warnings == []
    assert out.spec_source == "XX_Specification"
    assert out.quote_unit == "pack"
    assert out.normalization_strategy == "price_per_active_content"
    assert out.quote_category == "ACTIVE_CONTENT"
    assert out.comparable_unit == "LCU_PER_MG"
    assert out.comparable_scope == "active_content_mg"
    assert out.country_pipeline == "XX_pricing"
    assert "country=XX" in out.pricing_evidence


def test_adapt_warnings_negative_price_and_small_pack():
    """Negative price nulled + flagged; pack<1 clamped to 1 + flagged."""

    class DummyAdapter(BaseAdapter):
        COUNTRY = "XX"
        CURRENCY = "XXD"
        VERSION = "1.0.0"

        def extract_price(self, row):
            return safe_float(row.get("price")), "price"

        def extract_spec(self, row):
            return parse_specification(row.get("spec", ""))

        def extract_pack_size(self, row):
            return safe_float(row.get("pack"), default=1.0)

        @classmethod
        def price_semantics_doc(cls):
            return "Dummy."

    a = DummyAdapter()
    out = a.adapt({"price": "-5.00", "spec": "100mg", "pack": "0.5"})
    assert out.price_raw is None
    assert any("NEGATIVE_PRICE" in w for w in out.warnings)
    assert out.pack_size == 1.0
    assert any("PACK_SIZE_BELOW_1" in w for w in out.warnings)
