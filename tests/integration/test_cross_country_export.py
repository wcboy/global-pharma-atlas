"""Cross-country comparator evidence export tests."""

import importlib
import shutil
from pathlib import Path

import duckdb
import pytest
from openpyxl import load_workbook

from bot003.dashboard.cross_country_export import (
    CrossCountryExportPayload,
    _conversion_context,
    _normalized_payload,
)


@pytest.fixture
def export_client(monkeypatch, tmp_path, tiny_db_path):
    export_db = tmp_path / "export_fixture.duckdb"
    shutil.copy(tiny_db_path, export_db)
    con = duckdb.connect(str(export_db))
    con.execute(
        """
        INSERT INTO Dim_Drug (
            Drug_ID, generic_name_en, generic_name_cn, brand_name_global,
            manufacturer, atc_code, ddd, ddd_uom
        )
        VALUES ('Drug_3914', 'Hydromorphone', '氢吗啡酮', 'Dilaudid-HP',
                'Mundipharma', 'N02AA03', 9.5, 'mg')
        """
    )
    con.close()

    monkeypatch.setenv("BOT002_DB_PATH", str(export_db))
    monkeypatch.setenv("BOT003_CORS_ORIGINS", "http://localhost:5173")
    monkeypatch.setenv("BOT003_EVIDENCE_EXPORT_DIR", str(tmp_path))

    import bot003.config

    importlib.reload(bot003.config)
    import bot003.db.connection

    importlib.reload(bot003.db.connection)
    import bot003.dashboard.routes.pricing

    importlib.reload(bot003.dashboard.routes.pricing)
    import bot003.dashboard.app

    importlib.reload(bot003.dashboard.app)
    from bot003.dashboard.app import create_app

    return create_app().test_client(), tmp_path


def test_cross_country_export_writes_xlsx_with_data_and_audit_sheets(export_client):
    client, export_dir = export_client

    response = client.post(
        "/api/export/cross-country",
        json={
            "drugId": "Drug_3914",
            "drugLabel": "Hydromorphone (Dilaudid-HP)",
            "countries": ["AU"],
            "drugTypes": [],
            "provinces": [],
            "fxMode": "historical",
            "targetCurrency": "USD",
            "itExf": False,
            "ukPaf": False,
            "analyzeCombo": False,
            "splitByDrugType": False,
            "showCnAvg": False,
            "priceKindFilters": ["支付基准", "出厂价", "零售价", "挂网价"],
        },
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "success"
    assert body["rows_exported"] > 0
    assert body["file_name"].startswith("D2_BOT003_cross_country_Drug_3914_historical_USD_")
    assert body["file_name"].endswith(".xlsx")

    workbook_path = Path(body["file_path"])
    assert workbook_path.parent == export_dir
    assert workbook_path.exists()

    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    assert workbook.sheetnames == ["merged_data", "conversion_audit"]

    merged = workbook["merged_data"]
    merged_headers = [cell.value for cell in next(merged.iter_rows(min_row=1, max_row=1))]
    assert "export_timestamp" in merged_headers
    assert "Drug_ID" in merged_headers
    assert "Country" in merged_headers
    assert "Unit_Price_Export" in merged_headers
    assert "fx_mode" in merged_headers

    first_data_row = [cell.value for cell in next(merged.iter_rows(min_row=2, max_row=2))]
    row = dict(zip(merged_headers, first_data_row, strict=False))
    assert row["Drug_ID"] == "Drug_3914"
    assert row["Country"] == "AU"
    assert row["fx_mode"] == "historical"
    assert row["target_currency"] == "USD"

    audit = workbook["conversion_audit"]
    audit_headers = [cell.value for cell in next(audit.iter_rows(min_row=1, max_row=1))]
    audit_rows = [
        dict(zip(audit_headers, [cell.value for cell in row], strict=False))
        for row in audit.iter_rows(min_row=2)
    ]
    sections = {row["section"] for row in audit_rows}
    assert {"export_metadata", "filter_state", "conversion_used", "fx_raw_monthly"}.issubset(
        sections
    )
    assert any(row["key"] == "drugId" and row["value"] == "Drug_3914" for row in audit_rows)


def test_cross_country_export_requires_selected_drug(export_client):
    client, _export_dir = export_client

    response = client.post(
        "/api/export/cross-country",
        json={"countries": ["AU"], "fxMode": "raw", "targetCurrency": "USD"},
    )

    assert response.status_code == 422
    assert response.get_json()["status"] == "error"


def test_export_ppp_conversion_uses_factor_fallback_and_intl_target():
    payload = _normalized_payload(
        CrossCountryExportPayload(drugId="Drug_CN", fxMode="ppp", targetCurrency="USD")
    )
    context = _conversion_context(
        {"Country": "CN", "Currency": "CNY"},
        payload,
        "2025",
        "06",
        {"monthly_rates": {}, "latest": {}, "country_currency": {"CN": "CNY"}},
        {"CN": {"2024": 3.5}},
    )

    assert payload.targetCurrency == "INTL"
    assert context["ppp_factor"] == pytest.approx(3.5)
    assert context["conversion_coefficient"] == pytest.approx(1 / 3.5)
    assert context["ppp_requested_year"] == "2025"
    assert context["ppp_resolved_year"] == "2024"
    assert context["ppp_fallback_applied"] is True
    assert context["ppp_fallback_reason"] == "year_above_cache_max"


def test_export_ppp_exact_year_hit_marks_no_fallback():
    payload = _normalized_payload(
        CrossCountryExportPayload(drugId="Drug_CN", fxMode="ppp", targetCurrency="USD")
    )
    context = _conversion_context(
        {"Country": "CN", "Currency": "CNY"},
        payload,
        "2024",
        "06",
        {"monthly_rates": {}, "latest": {}, "country_currency": {"CN": "CNY"}},
        {"CN": {"2024": 3.5}},
    )

    assert context["ppp_factor"] == pytest.approx(3.5)
    assert context["ppp_requested_year"] == "2024"
    assert context["ppp_resolved_year"] == "2024"
    assert context["ppp_fallback_applied"] is False
    assert context["ppp_fallback_reason"] is None


def test_merged_core_headers_include_ppp_fallback_metadata_columns():
    from bot003.dashboard.cross_country_export import AUDIT_HEADERS, MERGED_CORE_HEADERS

    assert "ppp_requested_year" in MERGED_CORE_HEADERS
    assert "ppp_resolved_year" in MERGED_CORE_HEADERS
    assert "ppp_fallback_applied" in MERGED_CORE_HEADERS
    assert "ppp_fallback_reason" in MERGED_CORE_HEADERS
    assert "factor_year_used" in AUDIT_HEADERS
    assert "factor_fallback" in AUDIT_HEADERS


def test_export_ppp_year_below_cache_min_marks_fallback_reason():
    payload = _normalized_payload(
        CrossCountryExportPayload(drugId="Drug_TW", fxMode="ppp", targetCurrency="USD")
    )
    context = _conversion_context(
        {"Country": "TW", "Currency": "TWD"},
        payload,
        "1999",
        "02",
        {"monthly_rates": {}, "latest": {}, "country_currency": {"TW": "TWD"}},
        {"TW": {"2000": 20.78, "2001": 20.39}},
    )

    assert context["ppp_factor"] == pytest.approx(20.78)
    assert context["ppp_requested_year"] == "1999"
    assert context["ppp_resolved_year"] == "2000"
    assert context["ppp_fallback_applied"] is True
    assert context["ppp_fallback_reason"] == "year_below_cache_min"
