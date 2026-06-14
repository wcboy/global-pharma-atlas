"""CN national-negotiation purchase-price incremental ETL tests."""

from __future__ import annotations

import duckdb
import pandas as pd
from etl import price_policy_fact_cn_nrdl_purchase as nrdl


def test_transform_purchase_frame_maps_to_cn_washed_contract_and_filters_years():
    raw = pd.DataFrame(
        [
            {
                "采购时间": "2017-12-31",
                "通用名": "应过滤药",
                "注册名称": "应过滤药片",
                "招采药品代码": "XOLD",
                "采购价格": 1,
                "单位制剂价格": 1,
                "医保区划名称": "北京市",
            },
            {
                "采购时间": "2018-01-02",
                "通用名": "阿卡波糖",
                "注册名称": "阿卡波糖片",
                "招采药品代码": "XA10BFA001A001010000001",
                "采购价格": "12.34",
                "单位制剂价格": "0.411333",
                "医保区划名称": "上海市",
                "生产企业名称": "测试药企",
                "剂型名称": "片剂",
                "规格名称": "50mg",
                "最小包装数量": 30,
                "项目名称": "国家谈判药品",
            },
            {
                "采购时间": "2024-01-01",
                "通用名": "应过滤药2",
                "注册名称": "应过滤药2片",
                "招采药品代码": "XNEW",
                "采购价格": 2,
                "单位制剂价格": 2,
                "医保区划名称": "北京市",
            },
        ]
    )

    out = nrdl.transform_purchase_frame(raw)

    assert len(out) == 1
    row = out.iloc[0]
    assert row["source"] == nrdl.SOURCE_LABEL
    assert row["year"] == 2018
    assert row["month"] == 1
    assert row["generic_name_cn"] == "阿卡波糖"
    assert row["original_drug_name"] == "阿卡波糖片"
    assert row["CN_drug_code"] == "XA10BFA001A001010000001"
    assert row["CN_listing_price"] == "12.34"
    assert row["CN_unit_comparable_price"] == "0.411333"
    assert row["CN_province"] == "上海市"
    assert row["CN_manufacturer"] == "测试药企"
    assert row["CN_dosage_form"] == "片剂"
    assert row["CN_strength"] == "50mg"
    assert row["CN_conversion_ratio"] == "30"
    assert row["CN_price_formation"] == "国家谈判药品"
    assert out.columns.tolist() == nrdl.CN_WASHED_COLUMNS


def test_prepare_priced_chunk_marks_source_and_pipeline():
    washed = pd.DataFrame(
        [
            {
                "country": "CN",
                "currency": "CNY",
                "source": nrdl.SOURCE_LABEL,
                "year": 2020,
                "month": 5,
                "original_drug_name": "阿卡波糖片",
                "generic_name_cn": "阿卡波糖",
                "CN_strength": "50mg",
                "CN_dosage_form": "片剂",
                "CN_manufacturer": "测试药企",
                "CN_drug_code": "XA10BFA001A001010000001",
                "CN_conversion_ratio": "30",
                "CN_listing_price": "12.0",
                "CN_province": "上海市",
                "CN_unit_comparable_price": "0.4",
                "CN_listing_time": "2020-05-01",
                "CN_transaction_status_202506": None,
            }
        ]
    )
    for col in nrdl.CN_WASHED_COLUMNS:
        if col not in washed:
            washed[col] = None
    washed = washed[nrdl.CN_WASHED_COLUMNS]
    resolver_lookup = {
        ("阿卡波糖", "XA10BFA001A001010000001"): {
            "Drug_ID": "Drug_123",
            "Match_Type": "CN_Dict",
            "Confidence": 0.95,
            "Matched_Name": "阿卡波糖",
            "Conflict_Flag": False,
        }
    }

    priced = nrdl.prepare_priced_chunk(washed, resolver_lookup=resolver_lookup, ddd_lookup={})

    assert priced.loc[0, "Drug_ID"] == "Drug_123"
    assert priced.loc[0, "Country_Pipeline"] == nrdl.PIPELINE_TAG
    assert f"data_source={nrdl.SOURCE_LABEL}" in priced.loc[0, "Pricing_Evidence"]
    assert priced.loc[0, "Price_Raw"] == 0.4
    assert priced.loc[0, "source"] == nrdl.SOURCE_LABEL


def test_append_priced_dataframe_to_warehouse_replaces_only_nrdl_pipeline(tmp_path):
    db = tmp_path / "warehouse.duckdb"
    con = duckdb.connect(str(db))
    con.execute(
        """
        CREATE TABLE Fact_Pricing (
            fact_id INTEGER,
            Drug_ID VARCHAR,
            Country VARCHAR,
            Currency VARCHAR,
            Year INTEGER,
            Month INTEGER,
            Price_Raw DOUBLE,
            Unit_Price_Raw DOUBLE,
            Price_Per_DDD DOUBLE,
            Normalized_Spec_Value DOUBLE,
            Normalized_Spec_Unit VARCHAR,
            Pack_Size DOUBLE,
            Is_Liquid INTEGER,
            Is_Master_Fallback INTEGER,
            Match_Type VARCHAR,
            Match_Score DOUBLE,
            Is_Combination INTEGER,
            Dosage_Form_Std VARCHAR,
            Route_Group VARCHAR,
            Drug_Type VARCHAR,
            UK_Tariff_Category VARCHAR,
            detail_id INTEGER,
            Quote_Unit VARCHAR,
            Normalization_Strategy VARCHAR,
            Quote_Category VARCHAR,
            Comparable_Unit VARCHAR,
            Comparable_Scope VARCHAR,
            Country_Pipeline VARCHAR,
            Pricing_Evidence VARCHAR,
            Resolver_Evidence VARCHAR,
            Resolver_Block_Reason VARCHAR
        )
        """
    )
    con.execute(
        """
        CREATE TABLE Detail_CN (
            detail_id INTEGER,
            generic_name_cn VARCHAR,
            CN_listing_price VARCHAR,
            CN_unit_comparable_price VARCHAR
        )
        """
    )
    con.execute(
        """
        CREATE TABLE Audit_Log (
            log_id INTEGER,
            timestamp TIMESTAMP,
            action VARCHAR,
            country VARCHAR,
            affected_rows INTEGER,
            description VARCHAR,
            source_file VARCHAR,
            checksum VARCHAR
        )
        """
    )
    con.execute(
        "INSERT INTO Fact_Pricing (fact_id, Drug_ID, Country, Country_Pipeline, detail_id) "
        "VALUES (1, 'Drug_keep', 'CN', 'CN_pricing', 10), "
        "(2, 'Drug_old', 'CN', ?, 11)",
        [nrdl.PIPELINE_TAG],
    )
    con.execute("INSERT INTO Detail_CN VALUES (10, '保留药', '1', '1'), (11, '旧增量药', '2', '2')")
    con.close()

    priced = pd.DataFrame(
        [
            {
                "Drug_ID": "Drug_new",
                "country": "CN",
                "currency": "CNY",
                "year": 2021,
                "month": 6,
                "Price_Raw": 3.0,
                "Unit_Price_Raw": 0.03,
                "Price_Per_DDD": None,
                "Spec_Value": 100.0,
                "Spec_Unit": "mg",
                "Pack_Size": 1.0,
                "Is_Liquid": 0,
                "Match_Type": "CN_Dict",
                "Confidence": 0.95,
                "Conflict_Flag": False,
                "Dosage_Form_Std": "Tablet",
                "Route_Group": "Oral",
                "Quote_Unit": "pack",
                "Normalization_Strategy": "price_per_active_content",
                "Quote_Category": "ACTIVE_CONTENT",
                "Comparable_Unit": "LCU_PER_MG",
                "Comparable_Scope": "active_content_mg",
                "Country_Pipeline": nrdl.PIPELINE_TAG,
                "Pricing_Evidence": f"data_source={nrdl.SOURCE_LABEL}",
                "Resolver_Evidence": "",
                "Resolver_Block_Reason": "",
                "generic_name_cn": "新增药",
                "CN_listing_price": "3",
                "CN_unit_comparable_price": "3",
            }
        ]
    )

    result = nrdl.append_priced_dataframe_to_warehouse(
        priced, db_path=db, source_file=nrdl.SOURCE_LABEL
    )

    con = duckdb.connect(str(db), read_only=True)
    try:
        rows = con.execute(
            "SELECT Drug_ID, Country_Pipeline FROM Fact_Pricing ORDER BY fact_id"
        ).fetchall()
        details = con.execute("SELECT generic_name_cn FROM Detail_CN ORDER BY detail_id").fetchall()
        audit = con.execute(
            "SELECT action, country, affected_rows, source_file FROM Audit_Log"
        ).fetchall()
    finally:
        con.close()

    assert result["removed_existing_rows"] == 1
    assert result["inserted_rows"] == 1
    assert rows == [("Drug_keep", "CN_pricing"), ("Drug_new", nrdl.PIPELINE_TAG)]
    assert details == [("保留药",), ("新增药",)]
    assert audit == [("MERGE_PIPELINE", "CN", 1, nrdl.SOURCE_LABEL)]
