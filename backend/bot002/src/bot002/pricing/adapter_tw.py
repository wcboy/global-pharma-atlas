"""
adapter_TW.py — Taiwan (NHI Reimbursement Price) pricing adapter.

Price_Raw semantics:
    TW_Reimbursement_Price = 健保給付價 (NHI Reimbursement Price),
    set by the Bureau of NHI (BNHI/NHIA).

    ╔═══════════════════════════════════════════════════════════════════╗
    ║ What this price IS:                                              ║
    ║   Official per-unit NHI reimbursement price in NTD.              ║
    ║   This IS the actual insurance payment standard — hospitals and  ║
    ║   pharmacies are reimbursed exactly this amount per unit.         ║
    ║                                                                   ║
    ║ What this price is NOT:                                           ║
    ║   - NOT the hospital procurement cost (hospitals typically buy    ║
    ║     below reimbursement → 藥價差 drug price spread → profit).     ║
    ║   - NOT the patient copayment (varies by visit type).            ║
    ║                                                                   ║
    ║ Deviation from real reimbursement: ≈ 1.0×                         ║
    ║   This is the definitive NHI payment standard, adjusted every    ║
    ║   2 years via DET (Drug Expenditure Target).                     ║
    ║                                                                   ║
    ║ SPECIAL NOTE: ~44% of rows have Price=0. These represent:        ║
    ║   - Delisted drugs (退市/下架): no longer covered by NHI          ║
    ║   - Historical records with expired coverage                     ║
    ║   - Drugs transitioning between reimbursement tiers              ║
    ║   These are kept as 0 with warning "TW_ZERO_PRICE" for data     ║
    ║   integrity (user confirmed: preserve truth, do not NULL).       ║
    ╚═══════════════════════════════════════════════════════════════════╝

Data source: resolved_TW.csv
Spec source: TW_Ingredient (e.g. "OLANZAPINE 10 MG")
             fallback: TW_Strength + TW_Unit (only ~2.8% coverage)
Pack_Size: Always 1.0 (NHI price is per-unit)
"""

from __future__ import annotations

__version__ = "1.0.0"

import re

from bot002.pricing.adapter_base import AdapterResult, BaseAdapter, safe_float
from bot002.pricing.common import SpecResult, parse_spec

_MASS_PER_VOLUME = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*"
    r"(mg|g|mcg|ug|µg|μg|microg|microgram|micrograms|nanogram|nanograms|ng)\s*/\s*"
    r"(\d+(?:\.\d+)?|\.\d+)?\s*(ml|l)(?![a-zA-Z])",
    re.IGNORECASE,
)
_MASS_PER_WEIGHT = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*"
    r"(mg|g|mcg|ug|µg|μg|microg|microgram|micrograms|nanogram|nanograms|ng)\s*/\s*"
    r"(\d+(?:\.\d+)?|\.\d+)?\s*(g|gm|gram|grams|kg)(?![a-zA-Z])",
    re.IGNORECASE,
)
_SIMPLE_MASS = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*"
    r"(mg|g|mcg|ug|µg|μg|microg|microgram|micrograms|nanogram|nanograms|ng)(?!\s*/)",
    re.IGNORECASE,
)
_POTENCY_PER_VOLUME = re.compile(
    r"(\d+(?:\.\d+)?|\.\d+)\s*"
    r"(miu|m\.?i\.?u\.?|mu|m\.?u\.?|iu|i\.?u\.?|u|unit|units)\s*/\s*"
    r"(\d+(?:\.\d+)?|\.\d+)?\s*(ml|l)(?![a-zA-Z])",
    re.IGNORECASE,
)
_PRODUCT_NAME_POTENCY = re.compile(
    r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?|\.\d+)\s*"
    r"(m\.?i\.?u\.?|miu|m\.?u\.?|mu|k\.?i\.?u\.?|kiu|i\.?u\.?|iu|units?|u)(?![a-zA-Z])",
    re.IGNORECASE,
)

_MASS_TO_MG = {
    "mg": 1.0,
    "g": 1000.0,
    "mcg": 0.001,
    "ug": 0.001,
    "µg": 0.001,
    "μg": 0.001,
    "microg": 0.001,
    "microgram": 0.001,
    "micrograms": 0.001,
    "nanogram": 0.000001,
    "nanograms": 0.000001,
    "ng": 0.000001,
}
_POTENCY_TO_U = {
    "u": 1.0,
    "unit": 1.0,
    "units": 1.0,
    "iu": 1.0,
    "i.u.": 1.0,
    "i.u": 1.0,
    "miu": 1_000_000.0,
    "m.i.u.": 1_000_000.0,
    "m.i.u": 1_000_000.0,
    "mu": 1_000_000.0,
    "m.u.": 1_000_000.0,
    "m.u": 1_000_000.0,
    "kiu": 1_000.0,
    "k.i.u.": 1_000.0,
    "k.i.u": 1_000.0,
}

_VOLUME_TO_ML = {
    "ML": 1.0,
    "M.L": 1.0,
    "CC": 1.0,
    "L": 1000.0,
    "LITER": 1000.0,
    "LITRE": 1000.0,
    "L (LITER)": 1000.0,
    "L(LITER)": 1000.0,
    "MCL": 0.001,
    "UL": 0.001,
    "µL": 0.001,
}
_WEIGHT_TO_G = {
    "G": 1.0,
    "GM": 1.0,
    "GRAM": 1.0,
    "GRAMS": 1.0,
    "KG": 1000.0,
}
_ORAL_LIQUID_FORM_RE = re.compile(r"糖漿|糖浆|內服液|内服液|口服液|懸液|悬液", re.IGNORECASE)
_TW_PRICE_PER_ML_MAX = 20.0
_TW_PRICE_PER_G_MAX = 100.0
_HYDROXOCOBALAMIN_MCG_IN_TEXT = re.compile(
    r"(\d+(?:,\d{3})*|\d+(?:\.\d+)?|\.\d+)\s*(mcg|ug|µg|μg|microg|microgram|micrograms)(?![a-zA-Z])",
    re.IGNORECASE,
)
_HEPATITIS_B_IMMUNOGLOBULIN_RE = re.compile(
    r"hepatitis\s*b|anti[-\s]?hbs|antihepatitis\s*b|zutectra|b型肝炎",
    re.IGNORECASE,
)
_TW_PROBIOTIC_RE = re.compile(
    r"lactic\s+acid\s+bacter|lactobac|bifidobacter|streptococcus\s+faecalis|"
    r"probiotic|乳酸菌|益生菌|活菌",
    re.IGNORECASE,
)
_TW_PROBIOTIC_BILLION_RE = re.compile(
    r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?|\.\d+)\s*(?:billion|十億|亿|億)(?![a-zA-Z])",
    re.IGNORECASE,
)
_TW_ASPARAGINASE_RE = re.compile(r"asparaginase|leunase|天門冬醯胺酶|天门冬酰胺酶", re.IGNORECASE)
_TW_ASPARAGINASE_KU_RE = re.compile(r"\b(?:k\.?\s*u\.?|k\.?\s*i\.?\s*u\.?|kiu|ku)\b", re.IGNORECASE)


class AdapterTW(BaseAdapter):
    COUNTRY = "TW"
    CURRENCY = "TWD"
    VERSION = __version__

    def extract_price(self, row: dict) -> tuple[float | None, str]:
        """TW_Reimbursement_Price: per-unit NHI payment standard (NTD).

        Price=0 is preserved as 0.0 (not NULL) with a warning flag,
        per user directive — these represent delisted/historical drugs.
        """
        price = safe_float(row.get("TW_Reimbursement_Price"))
        if price == 55555.55:
            return (None, "TW_Reimbursement_Price")
        return (price, "TW_Reimbursement_Price")

    def adapt(self, row: dict):
        """Override adapt() to add TW_ZERO_PRICE warning."""
        result = super().adapt(row)
        raw_price = safe_float(row.get("TW_Reimbursement_Price"))
        if raw_price == 55555.55:
            result.warnings.append("TW_SENTINEL_PRICE")
        if result.price_raw is not None and result.price_raw == 0.0:
            result.warnings.append("TW_ZERO_PRICE")
        return result

    def extract_spec(self, row: dict):
        """Parse spec from TW_Ingredient (primary) or TW_Strength (fallback).

        TW_Ingredient embeds the spec, e.g.:
            "OLANZAPINE 10 MG"
            "FLUPENTIXOL (2HCL) .5 MG+MELITRACEN (HCL) 10 MG"
            "FLUPENTIXOL DECANOATE 20 MG/ML"
        """
        self._last_spec_source = "TW_Ingredient"

        structured_potency = self._extract_structured_potency(row)
        if structured_potency.value is not None:
            self._last_spec_source = "TW_Strength"
            return structured_potency

        hbig_name_potency = self._extract_hepatitis_b_immunoglobulin_product_name_potency(row)
        if hbig_name_potency.value is not None:
            if hbig_name_potency.method == "TW_TotalPotency":
                self._last_spec_source = "TW_Ingredient_x_TW_Strength"
            elif hbig_name_potency.method == "TW_ProductNamePotency":
                self._last_spec_source = "TW_Drug_Name"
            else:
                self._last_spec_source = "TW_Ingredient"
            return hbig_name_potency

        hydroxocobalamin_name_mass = self._extract_hydroxocobalamin_name_mass(row)
        if hydroxocobalamin_name_mass.value is not None:
            if hydroxocobalamin_name_mass.method == "TW_HydroxocobalaminClassificationMass":
                self._last_spec_source = "TW_Classification_Group"
            else:
                self._last_spec_source = "TW_Drug_Name"
            return hydroxocobalamin_name_mass

        probiotic_count = self._extract_probiotic_count(row)
        if probiotic_count.value is not None:
            self._last_spec_source = "TW_Ingredient"
            return probiotic_count

        total_weight_content = self._extract_mass_per_weight_container(row)
        if total_weight_content.value is not None:
            self._last_spec_source = "TW_Ingredient_x_TW_Strength"
            return total_weight_content

        total_content = self._extract_mass_per_container(row)
        if total_content.value is not None:
            self._last_spec_source = "TW_Ingredient_x_TW_Strength"
            return total_content

        oral_liquid_content = self._extract_oral_liquid_mass_per_volume_container(row)
        if oral_liquid_content.value is not None:
            self._last_spec_source = "TW_Ingredient_x_TW_Strength"
            return oral_liquid_content

        potency_content = self._extract_potency_per_container(row)
        if potency_content.value is not None:
            self._last_spec_source = "TW_Ingredient_x_TW_Strength"
            return potency_content

        name_potency = self._extract_potency_from_product_name(row)
        if name_potency.value is not None:
            self._last_spec_source = "TW_Drug_Name"
            return name_potency

        potency_strength = self._extract_potency_strength(row)
        if potency_strength.value is not None:
            self._last_spec_source = "TW_Strength"
            return potency_strength

        mass_strength = self._extract_structured_mass_strength(row)
        if mass_strength.value is not None:
            self._last_spec_source = "TW_Strength"
            return mass_strength

        if _has_unresolvable_mass_per_volume_container(row):
            return SpecResult(None, None, False, None)

        # Primary: parse from TW_Ingredient (100% coverage)
        ingredient = row.get("TW_Ingredient", "") or ""
        if ingredient:
            result = parse_spec(str(ingredient), country="TW")
            if result.value is not None:
                return result

        # Fallback: TW_Strength + TW_Unit (~2.8% coverage)
        strength = row.get("TW_Strength", "") or ""
        unit = row.get("TW_Unit", "") or ""
        if strength:
            if _is_ambiguous_plain_potency_strength(strength, unit):
                return SpecResult(None, None, False, None)
            spec_str = f"{strength}{unit}".strip()
            self._last_spec_source = "TW_Strength"
            return parse_spec(spec_str, country="TW")

        return parse_spec("", country="TW")  # Returns _NONE_RESULT

    def extract_pack_size(self, row: dict) -> float:
        """NHI price = per-unit. Pack_Size is always 1.0."""
        return 1.0

    @classmethod
    def price_semantics_doc(cls) -> str:
        return (
            "NHI Reimbursement Price (健保給付價): Official per-unit insurance "
            "payment standard. Equals actual NHI reimbursement amount. "
            "44% of rows = 0 (delisted/historical drugs). Adjusted every "
            "2 years via DET (Drug Expenditure Target)."
        )

    def _get_spec_source_field(self) -> str:
        return getattr(self, "_last_spec_source", "TW_Ingredient")

    def extract_quote_unit(self, row: dict) -> str:
        if _is_tw_price_per_volume_quote(row):
            return "ML"
        if _is_tw_price_per_gram_quote(row):
            return "GM"
        if _has_tw_mass_per_weight_container(row):
            unit = str(row.get("TW_Unit") or "").strip().upper()
            return unit if unit in _WEIGHT_TO_G else "pack"
        return "pack"

    def normalization_strategy(self, row: dict) -> str:
        if _is_tw_hbig_protein_mass_without_potency(row):
            return "tw_hbig_protein_mg_unresolved_content"
        if _is_tw_probiotic_mass_without_count(row):
            return "tw_probiotic_mass_unresolved_content"
        if _is_tw_price_per_volume_quote(row):
            return "tw_price_per_ml_active_concentration"
        if _is_tw_price_per_gram_quote(row):
            return "tw_price_per_g_active_concentration"
        if _has_tw_mass_per_weight_container(row):
            return "tw_price_per_weight_container_active_content"
        return "price_per_active_content"

    def quote_category(self, row: dict, result: AdapterResult) -> str:
        if _is_tw_factor_viii_row(row, result):
            return "TW_FACTOR_VIII_POTENCY"
        if _is_tw_asparaginase_row(row) and result.spec_unit == "u":
            return "TW_ASPARAGINASE_KU_POTENCY"
        botulinum_family = _tw_botulinum_product_family(row)
        if botulinum_family and result.spec_unit == "u":
            return f"TW_BOTULINUM_{botulinum_family.upper()}_UNIT"
        if _is_tw_hbig_protein_mass_without_potency(row):
            return "TW_HBIG_PROTEIN_MASS_UNRESOLVED"
        if _is_tw_probiotic_mass_without_count(row):
            return "TW_PROBIOTIC_MASS_UNRESOLVED"
        if result.spec_unit == "cfu_billion":
            return "TW_PROBIOTIC_COUNT"
        if _is_tw_hydroxocobalamin_row(row) and result.spec_unit == "mg":
            return "TW_HYDROXOCOBALAMIN_ACTIVE_CONTENT"
        if result.spec_unit == "u":
            return "TW_BIOLOGIC_POTENCY"
        if _is_tw_price_per_volume_quote(row):
            return "TW_PRICE_PER_ML"
        if _is_tw_price_per_gram_quote(row):
            return "TW_PRICE_PER_G"
        if _has_tw_mass_per_weight_container(row):
            return "TW_WEIGHT_CONTAINER"
        return super().quote_category(row, result)

    def comparable_scope(self, row: dict, result: AdapterResult) -> str:
        if _is_tw_factor_viii_row(row, result):
            return "tw_factor_viii_potency_iu"
        if _is_tw_asparaginase_row(row) and result.spec_unit == "u":
            return "tw_asparaginase_ku_potency"
        botulinum_family = _tw_botulinum_product_family(row)
        if botulinum_family and result.spec_unit == "u":
            return f"tw_botulinum_{botulinum_family}_unit"
        if result.spec_unit == "cfu_billion":
            return "tw_probiotic_billion_cfu_proxy"
        if result.spec_unit == "u":
            return "tw_biologic_potency_iu"
        if _is_tw_price_per_volume_quote(row):
            return "tw_price_per_ml_active_concentration"
        if _is_tw_price_per_gram_quote(row):
            return "tw_price_per_g_active_concentration"
        return super().comparable_scope(row, result)

    def pricing_evidence(self, row: dict, result: AdapterResult) -> str:
        base = super().pricing_evidence(row, result)
        return (
            f"{base};tw_ingredient={str(row.get('TW_Ingredient') or '').strip()};"
            f"tw_strength={str(row.get('TW_Strength') or '').strip()};"
            f"tw_unit={str(row.get('TW_Unit') or '').strip()}"
        )

    def comparable_unit(self, row: dict, result: AdapterResult) -> str:
        if result.normalization_strategy.endswith("_unresolved_content"):
            return "UNRESOLVED"
        if result.spec_unit == "cfu_billion":
            return "LCU_PER_BILLION_CFU_PROXY"
        return super().comparable_unit(row, result)

    @staticmethod
    def _extract_structured_potency(row: dict) -> SpecResult:
        strength = safe_float(row.get("TW_Strength"))
        unit = _normalize_potency_unit(str(row.get("TW_Unit") or ""))
        if _is_tw_asparaginase_ku_override(row, strength, unit):
            return SpecResult(
                value=(strength or 0.0) * 1000.0,
                unit="u",
                is_liquid=False,
                method="TW_AsparaginaseKUPotency",
            )
        unit_factor = _POTENCY_TO_U.get(unit)
        if unit_factor is None and unit == "u(unit)" and _tw_botulinum_product_family(row):
            unit_factor = 1.0
        if strength is None or strength <= 0 or unit_factor is None:
            return SpecResult(None, None, False, None)

        product_name_potency = AdapterTW._extract_potency_from_product_name(row)
        explicit_text_potency = AdapterTW._extract_potency_from_all_text(row)
        structured_value = strength * unit_factor
        if _is_tw_botulinum_unit_quote(row, strength, unit):
            return SpecResult(
                value=structured_value,
                unit="u",
                is_liquid=False,
                method="TW_BotulinumUnitQuote",
            )
        if _is_tw_factor_viii_per_unit_reimbursement(row, structured_value, unit):
            return SpecResult(
                value=structured_value,
                unit="u",
                is_liquid=False,
                method="TW_FactorVIIIPerUnitQuote",
            )
        if (
            product_name_potency.value is not None
            and product_name_potency.value > structured_value * 100.0
        ):
            return SpecResult(None, None, False, None)
        if (
            explicit_text_potency.value is not None
            and explicit_text_potency.value > structured_value * 100.0
        ):
            return SpecResult(None, None, False, None)

        text = _tw_all_text(row)
        has_potency_context = re.search(
            r"\b(?:iu|i\.u\.|u|unit|units|kiu)\b|國際單位|單位", text, re.IGNORECASE
        )
        if not has_potency_context:
            return SpecResult(None, None, False, None)

        return SpecResult(
            value=structured_value,
            unit="u",
            is_liquid=False,
            method="TW_StructuredPotency",
        )

    @staticmethod
    def _extract_hepatitis_b_immunoglobulin_product_name_potency(row: dict) -> SpecResult:
        if not _is_tw_hepatitis_b_immunoglobulin_row(row):
            return SpecResult(None, None, False, None)
        potency_per_container = AdapterTW._extract_potency_per_container(row)
        if potency_per_container.value is not None:
            return potency_per_container
        product_name_potency = AdapterTW._extract_potency_from_product_name(row)
        if product_name_potency.value is not None:
            return product_name_potency
        return AdapterTW._extract_potency_from_all_text(row)

    @staticmethod
    def _extract_probiotic_count(row: dict) -> SpecResult:
        if not _is_tw_probiotic_row(row):
            return SpecResult(None, None, False, None)
        matches = list(_TW_PROBIOTIC_BILLION_RE.finditer(_tw_all_text(row)))
        if not matches:
            return SpecResult(None, None, False, None)
        value = safe_float(matches[-1].group(1).replace(",", ""))
        if value is None or value <= 0:
            return SpecResult(None, None, False, None)
        return SpecResult(
            value=value,
            unit="cfu_billion",
            is_liquid=False,
            method="TW_ProbioticBillionCount",
        )

    @staticmethod
    def _extract_hydroxocobalamin_name_mass(row: dict) -> SpecResult:
        if not _is_tw_hydroxocobalamin_row(row):
            return SpecResult(None, None, False, None)
        product_text = " ".join(
            str(row.get(col) or "")
            for col in (
                "TW_Drug_Name_EN",
                "TW_Drug_Name_ZH",
                "original_drug_name",
                "TW_Classification_Group",
            )
        )
        matches = list(_HYDROXOCOBALAMIN_MCG_IN_TEXT.finditer(product_text))
        if not matches:
            return SpecResult(None, None, False, None)
        value = safe_float(matches[-1].group(1).replace(",", ""))
        unit = matches[-1].group(2).lower()
        if value is None:
            return SpecResult(None, None, False, None)
        method = (
            "TW_HydroxocobalaminClassificationMass"
            if _HYDROXOCOBALAMIN_MCG_IN_TEXT.search(str(row.get("TW_Classification_Group") or ""))
            else "TW_HydroxocobalaminProductNameMass"
        )
        return SpecResult(
            value=value * _MASS_TO_MG[unit],
            unit="mg",
            is_liquid=False,
            method=method,
        )

    @staticmethod
    def _extract_mass_per_container(row: dict) -> SpecResult:
        """Combine concentration in TW_Ingredient with container volume fields.

        TW NHI rows often store liquid drug strength as concentration in
        TW_Ingredient (e.g. 60 MG/ML) and container volume in TW_Strength /
        TW_Unit (e.g. 20 ML). For per-unit reimbursement prices, the comparable
        mg denominator is the total active content per container, not the
        concentration numerator alone.
        """
        ingredient = str(row.get("TW_Ingredient") or "")
        matches = list(_MASS_PER_VOLUME.finditer(ingredient))
        if not matches:
            return SpecResult(None, None, False, None)

        volume_value = safe_float(row.get("TW_Strength"))
        volume_unit = str(row.get("TW_Unit") or "").strip().upper()
        volume_factor = _VOLUME_TO_ML.get(volume_unit)
        if volume_value is None or volume_value <= 0 or volume_factor is None:
            return SpecResult(None, None, False, None)

        mg_per_ml = 0.0
        for match in matches:
            mass_value = safe_float(match.group(1))
            mass_unit = match.group(2).lower()
            denom_value = safe_float(match.group(3), default=1.0)
            denom_unit = match.group(4).lower()
            if mass_value is None or denom_value is None or denom_value <= 0:
                continue
            mass_mg = mass_value * _MASS_TO_MG[mass_unit]
            denom_ml = denom_value * (1000.0 if denom_unit == "l" else 1.0)
            mg_per_ml += mass_mg / denom_ml

        if _is_tw_price_per_volume_quote(row):
            total_mg = mg_per_ml
        else:
            total_mg = mg_per_ml * volume_value * volume_factor
        if total_mg <= 0:
            return SpecResult(None, None, False, None)
        return SpecResult(value=total_mg, unit="mg", is_liquid=True, method="TW_TotalContent")

    @staticmethod
    def _extract_mass_per_weight_container(row: dict) -> SpecResult:
        ingredient = str(row.get("TW_Ingredient") or "")
        matches = list(_MASS_PER_WEIGHT.finditer(ingredient))
        if not matches:
            return SpecResult(None, None, False, None)

        weight_value = safe_float(row.get("TW_Strength"))
        weight_unit = str(row.get("TW_Unit") or "").strip().upper()
        weight_factor = _WEIGHT_TO_G.get(weight_unit)
        if weight_value is None or weight_value <= 0 or weight_factor is None:
            return SpecResult(None, None, False, None)

        mg_per_g = 0.0
        for match in matches:
            mass_value = safe_float(match.group(1))
            mass_unit = match.group(2).lower()
            denom_value = safe_float(match.group(3), default=1.0)
            denom_unit = match.group(4).upper()
            if mass_value is None or denom_value is None or denom_value <= 0:
                continue
            mass_mg = mass_value * _MASS_TO_MG[mass_unit]
            denom_g = denom_value * _WEIGHT_TO_G[denom_unit]
            mg_per_g += mass_mg / denom_g

        total_weight_g = 1.0 if _is_tw_price_per_gram_quote(row) else weight_value * weight_factor
        total_mg = mg_per_g * total_weight_g
        if total_mg <= 0:
            return SpecResult(None, None, False, None)
        return SpecResult(value=total_mg, unit="mg", is_liquid=False, method="TW_TotalContent")

    @staticmethod
    def _extract_oral_liquid_mass_per_volume_container(row: dict) -> SpecResult:
        if not _is_tw_oral_liquid_form(row):
            return SpecResult(None, None, False, None)
        ingredient = str(row.get("TW_Ingredient") or "")
        if _MASS_PER_VOLUME.search(ingredient) or _MASS_PER_WEIGHT.search(ingredient):
            return SpecResult(None, None, False, None)

        match = _SIMPLE_MASS.search(ingredient)
        if not match:
            return SpecResult(None, None, False, None)
        mass_value = safe_float(match.group(1))
        mass_unit = match.group(2).lower()
        if mass_value is None:
            return SpecResult(None, None, False, None)
        mass_mg = mass_value * _MASS_TO_MG[mass_unit]

        volume_value = safe_float(row.get("TW_Strength"))
        volume_unit = str(row.get("TW_Unit") or "").strip().upper()
        volume_factor = _VOLUME_TO_ML.get(volume_unit)
        if volume_value is None or volume_value <= 0 or volume_factor is None:
            return SpecResult(None, None, False, None)

        total_mg = (
            mass_mg
            if _is_tw_price_per_volume_quote(row)
            else mass_mg * volume_value * volume_factor
        )
        if total_mg <= 0:
            return SpecResult(None, None, False, None)
        return SpecResult(value=total_mg, unit="mg", is_liquid=True, method="TW_TotalContent")

    @staticmethod
    def _extract_potency_per_container(row: dict) -> SpecResult:
        ingredient = str(row.get("TW_Ingredient") or "")
        matches = list(_POTENCY_PER_VOLUME.finditer(ingredient))
        if not matches:
            return SpecResult(None, None, False, None)

        volume_value = safe_float(row.get("TW_Strength"))
        volume_unit = str(row.get("TW_Unit") or "").strip().upper()
        volume_factor = _VOLUME_TO_ML.get(volume_unit)
        if volume_value is None or volume_value <= 0 or volume_factor is None:
            return SpecResult(None, None, False, None)

        units_per_ml = 0.0
        for match in matches:
            potency_value = safe_float(match.group(1))
            potency_unit = _normalize_potency_unit(match.group(2))
            denom_value = safe_float(match.group(3), default=1.0)
            denom_unit = match.group(4).lower()
            if potency_value is None or denom_value is None or denom_value <= 0:
                continue
            denom_ml = denom_value * (1000.0 if denom_unit == "l" else 1.0)
            units_per_ml += potency_value * _POTENCY_TO_U[potency_unit] / denom_ml

        total_units = units_per_ml * volume_value * volume_factor
        if total_units <= 0:
            return SpecResult(None, None, False, None)
        return SpecResult(value=total_units, unit="u", is_liquid=True, method="TW_TotalPotency")

    @staticmethod
    def _extract_potency_strength(row: dict) -> SpecResult:
        strength = safe_float(row.get("TW_Strength"))
        unit = _normalize_potency_unit(str(row.get("TW_Unit") or ""))
        if strength is None or strength <= 0 or unit not in _POTENCY_TO_U:
            return SpecResult(None, None, False, None)
        return SpecResult(
            value=strength * _POTENCY_TO_U[unit],
            unit="u",
            is_liquid=False,
            method="TW_StrengthPotency",
        )

    @staticmethod
    def _extract_structured_mass_strength(row: dict) -> SpecResult:
        ingredient = str(row.get("TW_Ingredient") or "")
        if not _MASS_PER_VOLUME.search(ingredient):
            return SpecResult(None, None, False, None)

        strength = safe_float(row.get("TW_Strength"))
        unit = str(row.get("TW_Unit") or "").strip().lower()
        factor = _MASS_TO_MG.get(unit)
        if strength is None or strength <= 0 or factor is None:
            return SpecResult(None, None, False, None)

        return SpecResult(
            value=strength * factor,
            unit="mg",
            is_liquid=False,
            method="TW_StructuredMassStrength",
        )

    @staticmethod
    def _extract_potency_from_product_name(row: dict) -> SpecResult:
        return AdapterTW._extract_potency_from_texts(
            [
                str(row.get("TW_Drug_Name_EN") or ""),
                str(row.get("TW_Drug_Name_ZH") or ""),
            ],
            method="TW_ProductNamePotency",
        )

    @staticmethod
    def _extract_potency_from_all_text(row: dict) -> SpecResult:
        return AdapterTW._extract_potency_from_texts(
            [
                str(row.get("TW_Drug_Name_EN") or ""),
                str(row.get("TW_Drug_Name_ZH") or ""),
                str(row.get("TW_Ingredient") or ""),
                str(row.get("TW_Classification_Group") or ""),
            ],
            method="TW_TextPotency",
        )

    @staticmethod
    def _extract_potency_from_texts(candidates: list[str], *, method: str) -> SpecResult:
        values: list[float] = []
        for text in candidates:
            for match in _PRODUCT_NAME_POTENCY.finditer(text):
                raw_value = safe_float(match.group(1).replace(",", ""))
                unit = _normalize_potency_unit(match.group(2))
                if raw_value is None or unit not in _POTENCY_TO_U:
                    continue
                values.append(raw_value * _POTENCY_TO_U[unit])
        if not values:
            return SpecResult(None, None, False, None)
        return SpecResult(
            value=max(values),
            unit="u",
            is_liquid=False,
            method=method,
        )


def _normalize_potency_unit(unit: str) -> str:
    return unit.strip().lower().replace(" ", "")


def _is_ambiguous_plain_potency_strength(strength: object, unit: object) -> bool:
    value = safe_float(strength)
    if value is None or value <= 0 or value >= 1000:
        return False
    normalized = _normalize_potency_unit(str(unit or ""))
    if normalized in {"mu", "m.u.", "m.u", "miu", "m.i.u.", "m.i.u"}:
        return False
    return normalized in {"u", "unit", "units", "iu", "i.u.", "i.u", "u(unit)"}


def _has_unresolvable_mass_per_volume_container(row: dict) -> bool:
    ingredient = str(row.get("TW_Ingredient") or "")
    if not _MASS_PER_VOLUME.search(ingredient):
        return False
    strength = safe_float(row.get("TW_Strength"))
    unit = str(row.get("TW_Unit") or "").strip().upper()
    return strength is not None and strength > 0 and bool(unit) and unit not in _VOLUME_TO_ML


def _is_tw_oral_liquid_form(row: dict) -> bool:
    return _ORAL_LIQUID_FORM_RE.search(str(row.get("TW_Dosage_Form") or "")) is not None


def _has_tw_mass_per_weight_container(row: dict) -> bool:
    return _MASS_PER_WEIGHT.search(str(row.get("TW_Ingredient") or "")) is not None


def _has_tw_volume_container(row: dict) -> bool:
    value = safe_float(row.get("TW_Strength"))
    unit = str(row.get("TW_Unit") or "").strip().upper()
    return value is not None and value > 0 and unit in _VOLUME_TO_ML


def _is_tw_price_per_volume_quote(row: dict) -> bool:
    price = safe_float(row.get("TW_Reimbursement_Price"))
    return (
        price is not None
        and 0 < price < _TW_PRICE_PER_ML_MAX
        and _is_tw_oral_liquid_form(row)
        and _has_tw_volume_container(row)
    )


def _is_tw_price_per_gram_quote(row: dict) -> bool:
    price = safe_float(row.get("TW_Reimbursement_Price"))
    unit = str(row.get("TW_Unit") or "").strip().upper()
    return (
        price is not None
        and 0 < price < _TW_PRICE_PER_G_MAX
        and unit == "KG"
        and _has_tw_mass_per_weight_container(row)
    )


def _is_tw_factor_viii_row(row: dict, result: AdapterResult) -> bool:
    text = _tw_all_text(row).lower()
    return _has_tw_factor_viii_text(row) or (result.spec_unit == "u" and "viii" in text)


def _has_tw_factor_viii_text(row: dict) -> bool:
    text = _tw_all_text(row).lower()
    return "factor viii" in text or "factor 8" in text or "第八" in text


def _is_tw_factor_viii_per_unit_reimbursement(
    row: dict, structured_value: float, unit: str
) -> bool:
    if not _has_tw_factor_viii_text(row):
        return False
    if structured_value != 1.0 or unit not in {"u", "unit", "units", "iu", "i.u.", "i.u"}:
        return False
    text = str(row.get("TW_Classification_Group") or "")
    return (
        re.search(
            r"注射劑\s*,\s*1(?:\.0+)?\s*,?\s*(?:iu|u)\b|注射剂\s*,\s*1(?:\.0+)?\s*,?\s*(?:iu|u)\b",
            text,
            re.IGNORECASE,
        )
        is not None
    )


def _is_tw_asparaginase_row(row: dict) -> bool:
    return _TW_ASPARAGINASE_RE.search(_tw_all_text(row)) is not None


def _is_tw_asparaginase_ku_override(row: dict, strength: float | None, unit: str) -> bool:
    if strength is None or strength <= 0:
        return False
    if unit not in {"mu", "m.u.", "m.u", "miu", "m.i.u.", "m.i.u"}:
        return False
    if not _is_tw_asparaginase_row(row):
        return False
    return _TW_ASPARAGINASE_KU_RE.search(_tw_all_text(row)) is not None


def _tw_botulinum_product_family(row: dict) -> str | None:
    text = _tw_all_text(row).lower()
    if (
        "botulinum" not in text
        and "botox" not in text
        and "dysport" not in text
        and "xeomin" not in text
    ):
        return None
    if "dysport" in text or "haemagglutinin" in text or "hemagglutinin" in text:
        return "dysport"
    if "xeomin" in text:
        return "xeomin"
    if "botox" in text:
        return "botox"
    return "botulinum_a"


def _is_tw_botulinum_unit_quote(row: dict, strength: float, unit: str) -> bool:
    if _tw_botulinum_product_family(row) is None:
        return False
    if strength != 1.0 or (unit not in _POTENCY_TO_U and unit != "u(unit)"):
        return False
    unit_text = str(row.get("TW_Unit") or "").lower()
    group_text = str(row.get("TW_Classification_Group") or "").lower()
    return (
        "unit" in unit_text or re.search(r"\b1(?:\.0+)?\s*,?\s*(?:u|iu)\b", group_text) is not None
    )


def _tw_all_text(row: dict) -> str:
    return " ".join(
        str(row.get(col) or "")
        for col in (
            "TW_Ingredient",
            "TW_Drug_Name",
            "TW_Drug_Name_EN",
            "TW_Drug_Name_ZH",
            "original_drug_name",
            "TW_Classification_Group",
        )
    )


def _is_tw_hydroxocobalamin_row(row: dict) -> bool:
    text = _tw_all_text(row).lower()
    return "hydroxocobalamin" in text or "羥鈷胺" in text or "羟钴胺" in text


def _is_tw_hepatitis_b_immunoglobulin_row(row: dict) -> bool:
    text = _tw_all_text(row)
    return (
        bool(_HEPATITIS_B_IMMUNOGLOBULIN_RE.search(text))
        and re.search(r"immunoglobulin|immune globulin|免疫|血清球蛋白", text, re.IGNORECASE)
        is not None
    )


def _is_tw_hbig_protein_mass_without_potency(row: dict) -> bool:
    if not _is_tw_hepatitis_b_immunoglobulin_row(row):
        return False
    if _has_tw_hbig_potency_evidence(row):
        return False
    ingredient = str(row.get("TW_Ingredient") or "")
    return any(
        pattern.search(ingredient) is not None
        for pattern in (_MASS_PER_VOLUME, _MASS_PER_WEIGHT, _SIMPLE_MASS)
    )


def _has_tw_hbig_potency_evidence(row: dict) -> bool:
    text = _tw_all_text(row)
    if _POTENCY_PER_VOLUME.search(str(row.get("TW_Ingredient") or "")):
        return True
    if _PRODUCT_NAME_POTENCY.search(text):
        return True
    strength = safe_float(row.get("TW_Strength"))
    unit = _normalize_potency_unit(str(row.get("TW_Unit") or ""))
    return strength is not None and strength > 0 and unit in _POTENCY_TO_U


def _is_tw_probiotic_row(row: dict) -> bool:
    return _TW_PROBIOTIC_RE.search(_tw_all_text(row)) is not None


def _is_tw_probiotic_mass_without_count(row: dict) -> bool:
    if not _is_tw_probiotic_row(row):
        return False
    if _TW_PROBIOTIC_BILLION_RE.search(_tw_all_text(row)):
        return False
    ingredient = str(row.get("TW_Ingredient") or "")
    return any(
        pattern.search(ingredient) is not None
        for pattern in (_MASS_PER_VOLUME, _MASS_PER_WEIGHT, _SIMPLE_MASS)
    )
