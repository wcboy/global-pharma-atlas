"""
adapter_base.py — Base class for country pricing adapters.

Each country adapter converts a row from resolved_{CC}.csv into a
standardized AdapterResult, mapping raw fields to the Fact_Pricing
contract columns (Price_Raw, Spec_Value, Pack_Size, etc.).

Architecture:
    BaseAdapter (ABC)
      ├─ adapt(row) → AdapterResult     [template method]
      ├─ extract_price(row)              [abstract — country-specific]
      ├─ extract_spec(row)               [abstract — country-specific]
      ├─ extract_pack_size(row)          [abstract — country-specific]
      └─ price_semantics_doc()           [abstract — documents what price means]

Utility:
    safe_float(val) — Robust float converter handling str/NaN/None/commas.
"""

from __future__ import annotations

__version__ = "1.0.0"

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

# ── Utility ──────────────────────────────────────────────────────────────────


def safe_float(val, *, default: float | None = None) -> float | None:
    """Convert *val* to float, returning *default* on failure.

    Handles:
        - None / NaN / empty string → default
        - str with commas (e.g. "1,234.56") → 1234.56
        - str with trailing whitespace
        - Already numeric types (int, float)
    """
    if val is None:
        return default
    if isinstance(val, float) and math.isnan(val):
        return default
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        val = val.strip()
        if not val or val.lower() in ("nan", "n/a", "-", "—", ""):
            return default
        try:
            return float(val.replace(",", ""))
        except ValueError:
            return default
    return default


# ── Output contract ──────────────────────────────────────────────────────────


@dataclass
class AdapterResult:
    """Standardized output from a country adapter.

    Maps to Fact_Pricing columns (Price_Raw → Unit_Price_Raw chain).
    """

    # Core pricing
    price_raw: float | None  # Local currency, per-pack price
    price_source: str  # Source column name (e.g. "JP_Price")
    price_semantics: str  # Real-world meaning of this price

    # Specification
    spec_value: float | None  # Normalized spec (mg-equivalent)
    spec_unit: str | None  # mg / ml / u / % / implicit_mg
    spec_source: str  # Source column (e.g. "JP_Specification")
    is_liquid: bool  # Liquid formulation flag

    # Pack size
    pack_size: float  # ≥ 1.0

    # Metadata
    currency: str  # ISO 4217
    quote_unit: str  # Raw price denominator (pack / ML / EA / billing_unit)
    normalization_strategy: str  # How Unit_Price_Raw should be interpreted
    quote_category: str  # Country/form-specific quote bucket
    comparable_unit: str  # Unit_Price_Raw denominator for comparisons
    comparable_scope: str  # Cross-country compatibility scope
    country_pipeline: str  # Country processing pipeline identifier
    pricing_evidence: str  # Compact audit trail for the pricing decision
    warnings: list[str] = field(default_factory=list)


# ── Abstract base ────────────────────────────────────────────────────────────


class BaseAdapter(ABC):
    """Abstract base for country-specific pricing adapters.

    Subclasses MUST define:
        COUNTRY  — ISO 2-letter code (e.g. "JP")
        CURRENCY — ISO 4217 code (e.g. "JPY")
        VERSION  — Semantic version string

    Subclasses MUST implement:
        extract_price(row)   → (price_raw: float|None, source_field: str)
        extract_spec(row)    → SpecResult from spec_parser
        extract_pack_size(row) → float (≥ 1.0)
        price_semantics_doc() → str describing what the price represents
    """

    COUNTRY: str = ""
    CURRENCY: str = ""
    VERSION: str = "0.0.0"

    @abstractmethod
    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """Extract Price_Raw and return (value, source_field_name)."""
        ...

    @abstractmethod
    def extract_spec(self, row: dict):
        """Extract specification via spec_parser. Returns SpecResult."""
        ...

    @abstractmethod
    def extract_pack_size(self, row: dict) -> float:
        """Extract or infer pack size. Must return ≥ 1.0."""
        ...

    @classmethod
    @abstractmethod
    def price_semantics_doc(cls) -> str:
        """Return a docstring explaining what Price_Raw represents in the
        real world and how it differs from actual insurance reimbursement."""
        ...

    def extract_quote_unit(self, row: dict) -> str:
        """Return the source quote denominator for Price_Raw."""
        return "pack"

    def normalization_strategy(self, row: dict) -> str:
        """Return a compact label for the comparable-unit normalization basis."""
        return "price_per_active_content"

    def quote_category(self, row: dict, result: AdapterResult) -> str:
        """Return the country/form bucket for this quote."""
        if result.normalization_strategy.endswith("_unresolved_content"):
            return "UNRESOLVED"
        if result.spec_unit == "u":
            return "POTENCY_UNIT"
        if result.spec_unit == "ml":
            return "VOLUME"
        if result.spec_unit in {"mg", "implicit_mg"}:
            return "ACTIVE_CONTENT"
        return "UNSPECIFIED"

    def comparable_unit(self, row: dict, result: AdapterResult) -> str:
        """Return the denominator represented by Unit_Price_Raw."""
        if result.normalization_strategy.endswith("_unresolved_content"):
            return "UNRESOLVED"
        if result.spec_unit == "u":
            return "LCU_PER_IU"
        if result.spec_unit == "ml":
            return "LCU_PER_ML"
        if result.spec_unit in {"mg", "implicit_mg"}:
            return "LCU_PER_MG"
        return "LCU_PER_UNKNOWN"

    def comparable_scope(self, row: dict, result: AdapterResult) -> str:
        """Return the compatibility scope for cross-country comparisons."""
        if result.normalization_strategy.endswith("_unresolved_content"):
            return "unresolved"
        if result.spec_unit == "u":
            return "potency_iu"
        if result.spec_unit == "ml":
            return "volume_ml"
        if result.spec_unit in {"mg", "implicit_mg"}:
            return "active_content_mg"
        return "unknown"

    def country_pipeline(self, row: dict, result: AdapterResult) -> str:
        """Return the country-specific pricing pipeline name."""
        return f"{self.COUNTRY}_pricing"

    def pricing_evidence(self, row: dict, result: AdapterResult) -> str:
        """Return a compact, grep-friendly audit trail for this pricing row."""
        return (
            f"country={self.COUNTRY};"
            f"price_source={result.price_source};"
            f"spec_source={result.spec_source};"
            f"quote_unit={result.quote_unit};"
            f"strategy={result.normalization_strategy};"
            f"spec_unit={result.spec_unit or ''};"
            f"spec_value={result.spec_value if result.spec_value is not None else ''};"
            f"pack_size={result.pack_size}"
        )

    def adapt(self, row: dict) -> AdapterResult:
        """Template method: extract → validate → assemble.

        This is the only public entry point. Subclasses should NOT
        override this; override the extract_* methods instead.
        """
        warnings: list[str] = []

        # 1. Price
        price_raw, price_src = self.extract_price(row)
        if price_raw is not None and price_raw < 0:
            warnings.append(f"NEGATIVE_PRICE:{price_raw}")
            price_raw = None

        # 2. Specification
        spec_result = self.extract_spec(row)
        spec_value = spec_result.value if spec_result else None
        spec_unit = spec_result.unit if spec_result else None
        spec_source = self._get_spec_source_field()
        is_liquid = spec_result.is_liquid if spec_result else False

        # 3. Pack size
        pack_size = self.extract_pack_size(row)
        if pack_size < 1.0:
            warnings.append(f"PACK_SIZE_BELOW_1:{pack_size}")
            pack_size = 1.0

        result = AdapterResult(
            price_raw=price_raw,
            price_source=price_src,
            price_semantics=self.price_semantics_doc(),
            spec_value=spec_value,
            spec_unit=spec_unit,
            spec_source=spec_source,
            is_liquid=is_liquid,
            pack_size=pack_size,
            currency=self.CURRENCY,
            quote_unit=self.extract_quote_unit(row),
            normalization_strategy=self.normalization_strategy(row),
            quote_category="",
            comparable_unit="",
            comparable_scope="",
            country_pipeline="",
            pricing_evidence="",
            warnings=warnings,
        )
        result.quote_category = self.quote_category(row, result)
        result.comparable_unit = self.comparable_unit(row, result)
        result.comparable_scope = self.comparable_scope(row, result)
        result.country_pipeline = self.country_pipeline(row, result)
        result.pricing_evidence = self.pricing_evidence(row, result)
        return result

    def _get_spec_source_field(self) -> str:
        """Override in subclass if spec comes from a non-standard field."""
        return f"{self.COUNTRY}_Specification"
