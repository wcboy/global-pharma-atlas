import duckdb

from bot003.dashboard.routes.drugs import _fetch_absolute_timeline_rows


def test_absolute_timeline_splits_ddd_prices_by_comparable_basis():
    con = duckdb.connect(":memory:")
    con.execute("""
        CREATE TABLE Fact_Pricing (
            Drug_ID VARCHAR,
            Country VARCHAR,
            Currency VARCHAR,
            Year INTEGER,
            Month INTEGER,
            Price_Per_DDD DOUBLE,
            Normalized_Spec_Value DOUBLE,
            Normalized_Spec_Unit VARCHAR,
            Dosage_Form_Std VARCHAR,
            Route_Group VARCHAR,
            Comparable_Unit VARCHAR,
            Quote_Unit VARCHAR,
            Normalization_Strategy VARCHAR,
            Quote_Category VARCHAR
        )
        """)
    con.executemany(
        """
        INSERT INTO Fact_Pricing VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                "Drug_3604",
                "UK",
                "GBP",
                2024,
                1,
                7.0,
                2.5,
                "mg",
                "TAB",
                "Oral",
                "LCU_PER_MG",
                "pack",
                "price_per_active_content",
                None,
            ),
            (
                "Drug_3604",
                "UK",
                "GBP",
                2024,
                1,
                9.0,
                2.5,
                "mg",
                "TAB",
                "Oral",
                "LCU_PER_MG",
                "pack",
                "price_per_active_content",
                None,
            ),
            (
                "Drug_3604",
                "UK",
                "GBP",
                2024,
                1,
                240.0,
                10.0,
                "mg",
                "INJ",
                "Parenteral",
                "LCU_PER_MG",
                "pack",
                "price_per_active_content",
                None,
            ),
            (
                "Drug_3604",
                "UK",
                "GBP",
                2024,
                1,
                None,
                15.0,
                "mg",
                "INJ",
                "Parenteral",
                "LCU_PER_MG",
                "pack",
                "price_per_active_content",
                None,
            ),
        ],
    )

    rows = _fetch_absolute_timeline_rows(con, "Drug_3604", "UK")

    by_label = {row["series_label"]: row for row in rows}
    assert set(by_label) == {
        "2.5 mg / TAB / Oral",
        "10 mg / INJ / Parenteral",
    }
    assert by_label["2.5 mg / TAB / Oral"]["median_price"] == 8.0
    assert by_label["10 mg / INJ / Parenteral"]["median_price"] == 240.0
    assert (
        by_label["2.5 mg / TAB / Oral"]["series_key"]
        != by_label["10 mg / INJ / Parenteral"]["series_key"]
    )


def test_absolute_timeline_splits_by_quote_category_when_form_route_are_coarse():
    con = duckdb.connect(":memory:")
    con.execute("""
        CREATE TABLE Fact_Pricing (
            Drug_ID VARCHAR,
            Country VARCHAR,
            Currency VARCHAR,
            Year INTEGER,
            Month INTEGER,
            Price_Per_DDD DOUBLE,
            Normalized_Spec_Value DOUBLE,
            Normalized_Spec_Unit VARCHAR,
            Dosage_Form_Std VARCHAR,
            Route_Group VARCHAR,
            Comparable_Unit VARCHAR,
            Quote_Unit VARCHAR,
            Normalization_Strategy VARCHAR,
            Quote_Category VARCHAR
        )
        """)
    con.executemany(
        """
        INSERT INTO Fact_Pricing VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                "Drug_3604",
                "KR",
                "KRW",
                2024,
                1,
                55.5,
                10.0,
                "mg",
                "OTHER",
                "Other",
                "LCU_PER_MG",
                "pack",
                "price_per_active_content",
                "KR_ATB_FORM_QUOTE",
            ),
            (
                "Drug_3604",
                "KR",
                "KRW",
                2024,
                1,
                3661.125,
                10.0,
                "mg",
                "OTHER",
                "Other",
                "LCU_PER_MG",
                "pack",
                "price_per_active_content",
                "KR_BIJ_FORM_QUOTE",
            ),
        ],
    )

    rows = _fetch_absolute_timeline_rows(con, "Drug_3604", "KR")

    assert {row["series_label"] for row in rows} == {
        "10 mg / OTHER / Other / KR_ATB_FORM_QUOTE",
        "10 mg / OTHER / Other / KR_BIJ_FORM_QUOTE",
    }
    assert {row["median_price"] for row in rows} == {55.5, 3661.125}


def test_absolute_timeline_label_distinguishes_non_pack_quote_units():
    con = duckdb.connect(":memory:")
    con.execute("""
        CREATE TABLE Fact_Pricing (
            Drug_ID VARCHAR,
            Country VARCHAR,
            Currency VARCHAR,
            Year INTEGER,
            Month INTEGER,
            Price_Per_DDD DOUBLE,
            Normalized_Spec_Value DOUBLE,
            Normalized_Spec_Unit VARCHAR,
            Dosage_Form_Std VARCHAR,
            Route_Group VARCHAR,
            Comparable_Unit VARCHAR,
            Quote_Unit VARCHAR,
            Normalization_Strategy VARCHAR,
            Quote_Category VARCHAR
        )
        """)
    con.executemany(
        """
        INSERT INTO Fact_Pricing VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                "Drug_2640",
                "TW",
                "TWD",
                2024,
                1,
                1.2,
                100000.0,
                "mg",
                "OTHER",
                "Other",
                "LCU_PER_MG",
                "GM",
                "tw_price_per_weight_container_active_content",
                "TW_WEIGHT_CONTAINER",
            ),
            (
                "Drug_2640",
                "TW",
                "TWD",
                2024,
                1,
                1.4,
                100000.0,
                "mg",
                "OTHER",
                "Other",
                "LCU_PER_MG",
                "KG",
                "tw_price_per_weight_container_active_content",
                "TW_WEIGHT_CONTAINER",
            ),
        ],
    )

    rows = _fetch_absolute_timeline_rows(con, "Drug_2640", "TW")

    assert {row["series_label"] for row in rows} == {
        "100000 mg / OTHER / Other / TW_WEIGHT_CONTAINER / GM",
        "100000 mg / OTHER / Other / TW_WEIGHT_CONTAINER / KG",
    }
