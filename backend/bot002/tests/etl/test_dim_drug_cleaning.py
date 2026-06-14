from __future__ import annotations

import duckdb
import pandas as pd

from bot002.etl.dim_drug_cleaning import (
    cleanup_meaningless_dim_drugs,
    filter_meaningless_dim_drugs,
    is_meaningless_generic_name,
)


def test_filter_meaningless_dim_drugs_removes_only_broad_placeholders():
    df = pd.DataFrame(
        [
            {"Drug_ID": "Drug_1", "generic_name_en": "combinations", "atc_code": "A01AA30"},
            {"Drug_ID": "Drug_2", "generic_name_en": "various", "atc_code": "A01AB11"},
            {
                "Drug_ID": "Drug_3",
                "generic_name_en": "ordinary salt combinations",
                "atc_code": "A02AD01",
            },
            {
                "Drug_ID": "Drug_4",
                "generic_name_en": "sodium fluoride, combinations",
                "atc_code": "A01AA51",
            },
            {"Drug_ID": "Drug_5", "generic_name_en": "methotrexate", "atc_code": "L04AX03"},
        ]
    )

    cleaned = filter_meaningless_dim_drugs(df)

    assert cleaned["Drug_ID"].tolist() == ["Drug_4", "Drug_5"]
    assert is_meaningless_generic_name("COMBINATIONS")
    assert is_meaningless_generic_name(" various combinations ")
    assert not is_meaningless_generic_name("sodium fluoride, combinations")
    assert not is_meaningless_generic_name("methotrexate")


def test_cleanup_meaningless_dim_drugs_deletes_dim_fact_and_detail_rows():
    con = duckdb.connect(":memory:")
    con.execute("""
        CREATE TABLE Dim_Drug (
            Drug_ID VARCHAR,
            generic_name_en VARCHAR,
            atc_code VARCHAR
        )
        """)
    con.execute("""
        CREATE TABLE Fact_Pricing (
            fact_id INTEGER,
            Drug_ID VARCHAR,
            Country VARCHAR,
            detail_id INTEGER
        )
        """)
    con.execute("CREATE TABLE Detail_TW (detail_id INTEGER, payload VARCHAR)")
    con.execute("CREATE TABLE Detail_FR (detail_id INTEGER, payload VARCHAR)")
    con.execute("""
        INSERT INTO Dim_Drug VALUES
        ('Drug_bad', 'combinations', 'A01AA30'),
        ('Drug_good_combo', 'sodium fluoride, combinations', 'A01AA51'),
        ('Drug_good', 'methotrexate', 'L04AX03')
        """)
    con.execute("""
        INSERT INTO Fact_Pricing VALUES
        (1, 'Drug_bad', 'TW', 101),
        (2, 'Drug_good_combo', 'TW', 102),
        (3, 'Drug_good', 'FR', 201)
        """)
    con.execute("INSERT INTO Detail_TW VALUES (101, 'delete'), (102, 'keep')")
    con.execute("INSERT INTO Detail_FR VALUES (201, 'keep')")

    result = cleanup_meaningless_dim_drugs(con, countries=("TW", "FR"))

    assert result["dim_drug_rows_deleted"] == 1
    assert result["fact_pricing_rows_deleted"] == 1
    assert result["detail_rows_deleted_by_table"] == {"Detail_TW": 1, "Detail_FR": 0}
    assert con.execute("SELECT Drug_ID FROM Dim_Drug ORDER BY Drug_ID").fetchall() == [
        ("Drug_good",),
        ("Drug_good_combo",),
    ]
    assert con.execute("SELECT fact_id FROM Fact_Pricing ORDER BY fact_id").fetchall() == [
        (2,),
        (3,),
    ]
    assert con.execute("SELECT detail_id FROM Detail_TW ORDER BY detail_id").fetchall() == [(102,)]
