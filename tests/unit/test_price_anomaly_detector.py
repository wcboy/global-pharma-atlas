import duckdb

from price_anomaly_detector import (
    AnomalyThresholds,
    SeriesPoint,
    detect_series_anomalies,
    fetch_monthly_series,
)


def _points(values: list[float]) -> list[SeriesPoint]:
    return [
        SeriesPoint(
            country="TW",
            drug_id="Drug_Test",
            currency="TWD",
            year=2024,
            month=index + 1,
            median_unit_price=value,
            min_unit_price=value,
            max_unit_price=value,
            row_count=1,
            detail_count=1,
        )
        for index, value in enumerate(values)
    ]


def test_stable_series_is_not_flagged() -> None:
    anomaly = detect_series_anomalies(_points([10.0, 10.1, 9.9, 10.2]))

    assert anomaly is None


def test_extreme_drop_and_rebound_are_recorded_as_jump_events() -> None:
    anomaly = detect_series_anomalies(_points([100.0, 98.0, 9.0, 95.0]))

    assert anomaly is not None
    assert "extreme_jump" in anomaly.anomaly_types
    assert anomaly.max_jump_factor >= 10.0
    assert [event["direction"] for event in anomaly.transition_events] == ["down", "up"]


def test_regular_multiple_price_levels_are_flagged() -> None:
    anomaly = detect_series_anomalies(_points([10.0, 20.0, 10.0, 20.0, 10.0, 20.0]))

    assert anomaly is not None
    assert "regular_oscillation" in anomaly.anomaly_types
    assert "multiple_price_levels" in anomaly.anomaly_types
    assert anomaly.multiple_factors == [2.0]


def test_thresholds_can_be_tuned_for_less_sensitive_scans() -> None:
    thresholds = AnomalyThresholds(jump_factor=20.0, range_ratio=20.0)
    anomaly = detect_series_anomalies(_points([10.0, 15.0, 10.0, 15.0]), thresholds)

    assert anomaly is None


def test_build_suspect_tables_keeps_distinct_pricing_bases_separate() -> None:
    from price_anomaly_detector import build_suspect_tables

    rows = []
    for month, value in enumerate([10.0, 10.0, 10.0, 10.0], start=1):
        rows.append(
            {
                "Country": "UK",
                "Drug_ID": "Drug_Zinc",
                "Currency": "GBP",
                "Year": 2024,
                "Month": month,
                "median_unit_price": value,
                "min_unit_price": value,
                "max_unit_price": value,
                "row_count": 1,
                "detail_count": 1,
                "spec_units": "mg",
                "quote_units": "pack",
                "normalization_strategies": "price_per_active_content",
                "drug_types": "Chemical",
                "dosage_forms": "Tablet",
                "route_groups": "Oral",
            }
        )
    for month, value in enumerate([1000.0, 1000.0, 1000.0, 1000.0], start=1):
        rows.append(
            {
                "Country": "UK",
                "Drug_ID": "Drug_Zinc",
                "Currency": "GBP",
                "Year": 2024,
                "Month": month,
                "median_unit_price": value,
                "min_unit_price": value,
                "max_unit_price": value,
                "row_count": 1,
                "detail_count": 1,
                "spec_units": "%",
                "quote_units": "pack",
                "normalization_strategies": "price_per_active_content",
                "drug_types": "Chemical",
                "dosage_forms": "Ointment",
                "route_groups": "Topical",
            }
        )

    suspect_rows, transition_rows, suspect_keys = build_suspect_tables(rows)

    assert suspect_rows == []
    assert transition_rows == []
    assert suspect_keys == set()


def test_build_suspect_tables_keeps_quote_units_separate() -> None:
    from price_anomaly_detector import build_suspect_tables

    rows = []
    for month, value in enumerate([10.0, 10.0, 10.0, 10.0], start=1):
        rows.append(
            {
                "Country": "US_NADAC",
                "Drug_ID": "Drug_Test",
                "Currency": "USD",
                "Year": 2024,
                "Month": month,
                "median_unit_price": value,
                "min_unit_price": value,
                "max_unit_price": value,
                "row_count": 1,
                "detail_count": 1,
                "spec_units": "mg",
                "quote_units": "EA",
                "normalization_strategies": "nadac_per_pricing_unit_active_content",
                "drug_types": "",
                "dosage_forms": "Tablet",
                "route_groups": "Oral",
            }
        )
    for month, value in enumerate([1000.0, 1000.0, 1000.0, 1000.0], start=1):
        rows.append(
            {
                "Country": "US_NADAC",
                "Drug_ID": "Drug_Test",
                "Currency": "USD",
                "Year": 2024,
                "Month": month,
                "median_unit_price": value,
                "min_unit_price": value,
                "max_unit_price": value,
                "row_count": 1,
                "detail_count": 1,
                "spec_units": "mg",
                "quote_units": "ML",
                "normalization_strategies": "nadac_per_pricing_unit_active_content",
                "drug_types": "",
                "dosage_forms": "Tablet",
                "route_groups": "Oral",
            }
        )

    suspect_rows, transition_rows, suspect_keys = build_suspect_tables(rows)

    assert suspect_rows == []
    assert transition_rows == []
    assert suspect_keys == set()


def test_build_suspect_tables_keeps_quote_categories_separate() -> None:
    from price_anomaly_detector import build_suspect_tables

    rows = []
    for month, value in enumerate([10.0, 10.0, 10.0, 10.0], start=1):
        rows.append(
            {
                "Country": "KR",
                "Drug_ID": "Drug_Test",
                "Currency": "KRW",
                "Year": 2024,
                "Month": month,
                "median_unit_price": value,
                "min_unit_price": value,
                "max_unit_price": value,
                "row_count": 1,
                "detail_count": 1,
                "spec_units": "mg",
                "quote_units": "pack",
                "normalization_strategies": "price_per_active_content",
                "quote_categories": "KR_BIJ_FORM_QUOTE",
                "comparable_units": "LCU_PER_MG",
                "comparable_scopes": "kr_bij_active_content",
                "country_pipelines": "KR_pricing",
                "drug_types": "",
                "dosage_forms": "INJ",
                "route_groups": "Parenteral",
            }
        )
    for month, value in enumerate([1000.0, 1000.0, 1000.0, 1000.0], start=1):
        rows.append(
            {
                "Country": "KR",
                "Drug_ID": "Drug_Test",
                "Currency": "KRW",
                "Year": 2024,
                "Month": month,
                "median_unit_price": value,
                "min_unit_price": value,
                "max_unit_price": value,
                "row_count": 1,
                "detail_count": 1,
                "spec_units": "mg",
                "quote_units": "pack",
                "normalization_strategies": "price_per_active_content",
                "quote_categories": "KR_CLQ_FORM_QUOTE",
                "comparable_units": "LCU_PER_MG",
                "comparable_scopes": "kr_clq_active_content",
                "country_pipelines": "KR_pricing",
                "drug_types": "",
                "dosage_forms": "LIQ",
                "route_groups": "Oral",
            }
        )

    suspect_rows, transition_rows, suspect_keys = build_suspect_tables(rows)

    assert suspect_rows == []
    assert transition_rows == []
    assert suspect_keys == set()


def test_fetch_monthly_series_excludes_unmapped_pseudo_drugs_by_default() -> None:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE Dim_Drug (
            Drug_ID VARCHAR,
            generic_name_en VARCHAR,
            generic_name_cn VARCHAR,
            brand_name_global VARCHAR,
            manufacturer VARCHAR,
            atc_code VARCHAR
        )
        """
    )
    con.execute(
        """
        CREATE TABLE Fact_Pricing (
            Drug_ID VARCHAR,
            Country VARCHAR,
            Currency VARCHAR,
            Year INTEGER,
            Month INTEGER,
            Unit_Price_Raw DOUBLE,
            detail_id INTEGER,
            Quote_Unit VARCHAR,
            Normalization_Strategy VARCHAR,
            Normalized_Spec_Unit VARCHAR,
            Drug_Type VARCHAR,
            Dosage_Form_Std VARCHAR,
            Route_Group VARCHAR,
            Is_Combination VARCHAR,
            Is_Master_Fallback INTEGER,
            Normalized_Spec_Value DOUBLE,
            Match_Type VARCHAR
        )
        """
    )
    con.execute(
        "INSERT INTO Dim_Drug VALUES "
        "('Drug_Test', 'atezolizumab', NULL, NULL, NULL, 'L01FF05'), "
        "('UNMAPPED', 'Unmapped Product', NULL, NULL, NULL, NULL)"
    )
    con.execute(
        "INSERT INTO Fact_Pricing VALUES "
        "('Drug_Test', 'TW', 'TWD', 2024, 1, 10.0, 1, 'pack', "
        "'price_per_active_content', 'mg', 'Chemical', 'INJ', 'Parenteral', '0', 0, 1200.0, 'ROOT'), "
        "('UNMAPPED', 'TW', 'TWD', 2024, 1, 999.0, 2, 'pack', "
        "'price_per_active_content', 'mg', 'Chemical', 'INJ', 'Parenteral', '0', 0, 1200.0, 'UNMAPPED')"
    )

    rows = fetch_monthly_series(con, countries=["TW"])

    assert [row["Drug_ID"] for row in rows] == ["Drug_Test"]


def test_fetch_monthly_series_excludes_combination_products_by_default() -> None:
    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE Dim_Drug (
            Drug_ID VARCHAR,
            generic_name_en VARCHAR,
            generic_name_cn VARCHAR,
            brand_name_global VARCHAR,
            manufacturer VARCHAR,
            atc_code VARCHAR
        )
        """
    )
    con.execute(
        """
        CREATE TABLE Fact_Pricing (
            Drug_ID VARCHAR,
            Country VARCHAR,
            Currency VARCHAR,
            Year INTEGER,
            Month INTEGER,
            Unit_Price_Raw DOUBLE,
            detail_id INTEGER,
            Quote_Unit VARCHAR,
            Normalization_Strategy VARCHAR,
            Normalized_Spec_Unit VARCHAR,
            Drug_Type VARCHAR,
            Dosage_Form_Std VARCHAR,
            Route_Group VARCHAR,
            Is_Combination VARCHAR,
            Is_Master_Fallback INTEGER,
            Normalized_Spec_Value DOUBLE,
            Match_Type VARCHAR
        )
        """
    )
    con.execute(
        "INSERT INTO Dim_Drug VALUES "
        "('Drug_Test', 'test', NULL, NULL, NULL, 'A00AA00'), "
        "('Drug_Combo', 'combo', NULL, NULL, NULL, 'A00AA01')"
    )
    con.execute(
        "INSERT INTO Fact_Pricing VALUES "
        "('Drug_Test', 'FR', 'EUR', 2024, 1, 10.0, 1, 'pack', "
        "'price_per_active_content', 'mg', 'Chemical', 'TAB', 'Oral', '0', 0, 10.0, 'ROOT'), "
        "('Drug_Combo', 'FR', 'EUR', 2024, 1, 999.0, 2, 'pack', "
        "'price_per_active_content', 'mg', 'Chemical', 'TAB', 'Oral', '1', 0, 0.02, 'ROOT')"
    )

    rows = fetch_monthly_series(con, countries=["FR"])

    assert [row["Drug_ID"] for row in rows] == ["Drug_Test"]
