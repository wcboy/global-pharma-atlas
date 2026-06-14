"""Cross-Country comparator filter and adjustment behavior tests."""

import importlib
import shutil

import duckdb
import pytest


@pytest.fixture
def cross_country_client(monkeypatch, tmp_path, tiny_db_path):
    db_path = tmp_path / "cross_country_fixture.duckdb"
    shutil.copy(tiny_db_path, db_path)
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        INSERT INTO Dim_Drug (
            Drug_ID, generic_name_en, generic_name_cn, brand_name_global,
            manufacturer, atc_code, ddd, ddd_uom
        )
        VALUES
            ('Drug_IT_OPT', 'Italian Test Drug', '意大利测试药', 'ITBrand',
             'Maker', 'A00AA00', 1, 'mg'),
            ('Drug_COMBO', 'Combo Test Drug', '复方测试药', 'ComboBrand',
             'Maker', 'A00AA01', 1, 'mg'),
            ('Drug_KIND', 'Kind Test Drug', '价格口径测试药', 'KindBrand',
             'Maker', 'A00AA02', 1, 'mg')
        """
    )
    con.execute(
        """
        INSERT INTO Fact_Pricing (
            fact_id, Drug_ID, Country, Currency, Year, Month, Price_Raw,
            Unit_Price_Raw, Price_Per_DDD, Normalized_Spec_Value,
            Normalized_Spec_Unit, Pack_Size, Is_Liquid, Is_Master_Fallback,
            Match_Type, Match_Score, Is_Combination, Dosage_Form_Std,
            Route_Group, Drug_Type, UK_Tariff_Category, detail_id
        )
        VALUES
            (900001, 'Drug_IT_OPT', 'IT', 'EUR', 2025, 6, 1000, 100,
             NULL, 10, 'mg', 10, 0, 0, 'Exact', 1, 0, 'TAB', 'Oral',
             NULL, NULL, 51412),
            (900002, 'Drug_COMBO', 'AU', 'AUD', 2025, 6, 100, 999,
             NULL, 10, 'mg', 4, 0, 0, 'Exact', 1, 1, 'TAB', 'Oral',
             NULL, NULL, 1089485),
            (900003, 'Drug_KIND', 'AU', 'AUD', 2025, 6, 10, 1,
             NULL, 10, 'mg', 10, 0, 0, 'Exact', 1, 0, 'TAB', 'Oral',
             NULL, NULL, 1089485),
            (900004, 'Drug_KIND', 'CN', 'CNY', 2025, 6, 20, 2,
             NULL, 10, 'mg', 10, 0, 0, 'Exact', 1, 0, 'TAB', 'Oral',
             NULL, NULL, 862339)
        """
    )
    con.close()

    monkeypatch.setenv("BOT002_DB_PATH", str(db_path))
    monkeypatch.setenv("BOT003_CORS_ORIGINS", "http://localhost:5173")

    import bot003.config

    importlib.reload(bot003.config)
    import bot003.db.connection

    importlib.reload(bot003.db.connection)
    import bot003.dashboard.routes.pricing

    importlib.reload(bot003.dashboard.routes.pricing)
    import bot003.dashboard.app

    importlib.reload(bot003.dashboard.app)
    from bot003.dashboard.app import create_app

    return create_app().test_client()


def test_it_exfactory_optimization_uses_current_detail_columns(cross_country_client):
    response = cross_country_client.get("/api/chart?drug=Drug_IT_OPT&country=IT&opt=it_exf")

    assert response.status_code == 200
    body = response.get_json()
    assert body["series"]["IT"][0]["median"] == pytest.approx(100 / 1.65, rel=1e-6)


def test_combo_chart_uses_pack_price_divided_by_pack_size(cross_country_client):
    response = cross_country_client.get("/api/chart?drug=Drug_COMBO&country=AU&analyze_combo=true")

    assert response.status_code == 200
    body = response.get_json()
    assert body["series"]["AU"][0]["median"] == pytest.approx(25.0)


def test_price_kind_filter_restricts_cross_country_results(cross_country_client):
    response = cross_country_client.get("/api/chart?drug=Drug_KIND&price_kind=挂网价")

    assert response.status_code == 200
    body = response.get_json()
    assert set(body["series"]) == {"CN"}
