"""BOT002 warehouse schema constants — country detail tables and labels."""

COUNTRY_BRAND_COL: dict[str, tuple[str, str]] = {
    "AU": ("Detail_AU", "AU_Brand_Name"),
    "CN": ("Detail_CN", "CN_manufacturer"),
    "DE": ("Detail_DE", "DE_generic_name_en"),
    "FR": ("Detail_FR", "FR_Drug_Name"),
    "IT": ("Detail_IT", "IT_Name_and_Package"),
    "JP": ("Detail_JP", "JP_ProductName"),
    "KR": ("Detail_KR", "KR_Ingredient_Name"),
    "TW": ("Detail_TW", "TW_Drug_Name_EN"),
    "UK": ("Detail_UK", "UK_strength"),
    "US": ("Detail_US", "US_labeler_name"),
    "US_NADAC": ("Detail_US_NADAC", "generic_name_us"),
}

COUNTRY_LABELS: dict[str, str] = {
    "AU": "Australia",
    "CN": "China",
    "DE": "Germany",
    "FR": "France",
    "IT": "Italy",
    "JP": "Japan",
    "KR": "South Korea",
    "TW": "Taiwan",
    "UK": "United Kingdom",
    "US": "United States (Medicare ASP)",
    "US_NADAC": "United States (Medicaid NADAC)",
}

ALLOWED_TABLES: set[str] = {
    "Audit_Log",
    "Dim_ATC",
    "Dim_Drug",
    "Fact_Pricing",
    *(v[0] for v in COUNTRY_BRAND_COL.values()),
}
