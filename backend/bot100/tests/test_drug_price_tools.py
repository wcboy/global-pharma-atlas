"""Tests for BOT100 cross-country drug price database tools."""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

import pytest

_BOT100_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_BOT100_SRC) not in sys.path:
    sys.path.insert(0, str(_BOT100_SRC))

from bot100.harness.integration import _register_drug_price_tools  # noqa: E402
from bot100.harness.models import ToolPermission  # noqa: E402
from bot100.harness.runtime import HarnessRuntime  # noqa: E402
from bot100.harness.tools.config import ToolConfig  # noqa: E402
from bot100.harness.tools.drug_price import (  # noqa: E402
    DRUG_PRICE_TOOL_CLASSES,
    DrugPriceExportCrossCountryTool,
    DrugPriceGetChartTool,
    DrugPriceGetCountryDetailTool,
    DrugPriceGetCountrySummaryTool,
    DrugPriceGetDrugMetaTool,
    DrugPriceGetFiltersTool,
    DrugPriceGetFxRatesTool,
    DrugPriceGetPppFactorsTool,
    DrugPriceGetPricingTool,
    DrugPriceInspectFreshnessTool,
    DrugPriceMergeCountryTool,
    DrugPriceQueryWarehouseTool,
    DrugPriceRunPricingAdapterTool,
    DrugPriceSearchDrugsTool,
)
from bot100.mcp_server import MCPServer  # noqa: E402

EXPECTED_TOOL_NAMES = {
    "drug_price_search_drugs",
    "drug_price_get_drug_meta",
    "drug_price_get_filters",
    "drug_price_get_pricing",
    "drug_price_get_chart",
    "drug_price_get_country_summary",
    "drug_price_get_country_detail",
    "drug_price_get_fx_rates",
    "drug_price_get_ppp_factors",
    "drug_price_get_pivot",
    "drug_price_explorer_schema",
    "drug_price_explorer_browse",
    "drug_price_query_warehouse",
    "drug_price_inspect_freshness",
    "drug_price_validate_contract",
    "drug_price_export_cross_country",
    "drug_price_sync_snapshot",
    "drug_price_run_resolver",
    "drug_price_run_pricing_adapter",
    "drug_price_merge_country",
    "drug_price_bootstrap_warehouse",
}

AUTO_TOOLS = {
    "drug_price_search_drugs",
    "drug_price_get_drug_meta",
    "drug_price_get_filters",
    "drug_price_get_pricing",
    "drug_price_get_chart",
    "drug_price_get_country_summary",
    "drug_price_get_country_detail",
    "drug_price_get_fx_rates",
    "drug_price_get_ppp_factors",
    "drug_price_get_pivot",
    "drug_price_explorer_schema",
    "drug_price_explorer_browse",
    "drug_price_query_warehouse",
    "drug_price_inspect_freshness",
    "drug_price_validate_contract",
}

NOTIFY_TOOLS = {
    "drug_price_export_cross_country",
    "drug_price_sync_snapshot",
    "drug_price_run_resolver",
    "drug_price_run_pricing_adapter",
}

APPROVE_TOOLS = {
    "drug_price_merge_country",
    "drug_price_bootstrap_warehouse",
}


class FakeDashboardClient:
    base_url = "http://bot003.test"

    def __init__(self) -> None:
        self.get_calls: list[tuple[str, dict[str, Any]]] = []
        self.post_calls: list[tuple[str, dict[str, Any]]] = []

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        clean_params = {k: v for k, v in (params or {}).items() if v not in (None, "", [])}
        self.get_calls.append((path, clean_params))
        if path == "/api/search":
            return [{"drug_id": "D001", "generic_name_en": "Atorvastatin"}]
        if path == "/api/drug/D001":
            return {"drug_id": "D001", "country_counts": {"CN": 2, "US": 1}}
        if path == "/api/filters":
            return {"countries": [{"Country": "CN", "cnt": 2}], "country_labels": {"CN": "中国"}}
        if path == "/api/pricing":
            return {"CN": {"total": 2, "rows": [{"Currency": "CNY", "Unit_Price_Raw": 1.2}]}}
        if path == "/api/chart":
            return {"series": {"CN": [{"period": "2024-01", "median": 1.2}]}, "currency_map": {"CN": "CNY"}}
        if path == "/api/country/CN/summary":
            return {"drug_id": "D001", "year": 2024, "stats": {"total_records": 2}}
        if path == "/api/country/CN/detail":
            return {"drug_id": "D001", "country": "CN", "data": [{"detail_id": 7}]}
        if path == "/api/fx_rates":
            return {"latest": {"USD": 7.1, "CNY": 1.0}, "country_currency": {"CN": "CNY"}}
        if path == "/api/ppp_factors":
            return {"CN": {"2024": 4.2}}
        raise AssertionError(f"unexpected GET {path} {clean_params}")

    def post(self, path: str, json_payload: dict[str, Any] | None = None) -> Any:
        self.post_calls.append((path, copy.deepcopy(json_payload or {})))
        if path == "/api/export/cross-country":
            return {
                "status": "success",
                "file_name": "D001.xlsx",
                "rows_exported": 2,
                "sheet_names": ["merged_data", "conversion_audit"],
            }
        raise AssertionError(f"unexpected POST {path} {json_payload}")


class FakeMaintenanceRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def query_warehouse(self, *, sql: str, limit: int) -> dict[str, Any]:
        self.calls.append(("query_warehouse", {"sql": sql, "limit": limit}))
        return {"columns": ["n"], "rows": [[2]], "row_count": 1}

    def inspect_freshness(self) -> dict[str, Any]:
        self.calls.append(("inspect_freshness", {}))
        return {"warehouse_exists": True, "per_country": {"CN": {"last_merged": "2026-05-13"}}}

    def validate_contract(self, *, db_path: str | None = None, baselines_path: str | None = None) -> dict[str, Any]:
        self.calls.append(("validate_contract", {"db_path": db_path, "baselines_path": baselines_path}))
        return {"passed": True, "fail_count": 0}

    def sync_snapshot(self, *, countries: list[str] | None = None, source_root: str | None = None) -> dict[str, Any]:
        self.calls.append(("sync_snapshot", {"countries": countries, "source_root": source_root}))
        return {"snapshot_id": "20260513", "countries": countries or ["CN"]}

    def run_resolver(self, *, country: str, raw_path: str | None = None) -> dict[str, Any]:
        self.calls.append(("run_resolver", {"country": country, "raw_path": raw_path}))
        return {"country": country, "rows_out": 10}

    def run_pricing_adapter(self, *, country: str, resolved_path: str | None = None) -> dict[str, Any]:
        self.calls.append(("run_pricing_adapter", {"country": country, "resolved_path": resolved_path}))
        return {"country": country, "rows_out": 10, "unit_price_nonnull": 9}

    def merge_country(self, *, country: str, priced_path: str | None = None) -> dict[str, Any]:
        self.calls.append(("merge_country", {"country": country, "priced_path": priced_path}))
        return {"country": country, "fact_rows_replaced": 10}

    def bootstrap_warehouse(self, *, confirm: str, source: str | None = None) -> dict[str, Any]:
        self.calls.append(("bootstrap_warehouse", {"confirm": confirm, "source": source}))
        return {"warehouse_path": "/tmp/master.duckdb", "archived_to": None}


@pytest.fixture
def tool_config(tmp_path: Path) -> ToolConfig:
    return ToolConfig(
        bot_root=str(tmp_path),
        data_dir=str(tmp_path / "data"),
        venv_python=sys.executable,
    )


def test_drug_price_api_tools_call_frontend_backed_dashboard_endpoints(
    tool_config: ToolConfig,
) -> None:
    client = FakeDashboardClient()

    assert DrugPriceSearchDrugsTool(tool_config, client=client).execute({"query": "ator"}).output["items"][0]["drug_id"] == "D001"
    assert DrugPriceGetDrugMetaTool(tool_config, client=client).execute({"drug_id": "D001"}).output["drug"]["country_counts"]["CN"] == 2
    assert DrugPriceGetFiltersTool(tool_config, client=client).execute({"drug": "D001", "country": ["CN"]}).output["filters"]["country_labels"]["CN"] == "中国"
    assert DrugPriceGetPricingTool(tool_config, client=client).execute({"drug": "D001", "country": ["CN"], "page": 1, "per_page": 20}).output["pricing"]["CN"]["total"] == 2
    assert DrugPriceGetChartTool(tool_config, client=client).execute({"drug": "D001", "country": ["CN"], "split_by_drug_type": True}).output["chart"]["currency_map"]["CN"] == "CNY"
    assert DrugPriceGetCountrySummaryTool(tool_config, client=client).execute({"country": "CN", "drug_id": "D001", "year": 2024}).output["summary"]["stats"]["total_records"] == 2
    assert DrugPriceGetCountryDetailTool(tool_config, client=client).execute({"country": "CN", "drug_id": "D001", "year": 2024, "limit": 100}).output["detail"]["data"][0]["detail_id"] == 7
    assert DrugPriceGetFxRatesTool(tool_config, client=client).execute({}).output["fx_rates"]["latest"]["USD"] == 7.1
    assert DrugPriceGetPppFactorsTool(tool_config, client=client).execute({}).output["ppp_factors"]["CN"]["2024"] == 4.2

    assert client.get_calls == [
        ("/api/search", {"q": "ator"}),
        ("/api/drug/D001", {}),
        ("/api/filters", {"drug": "D001", "country": ["CN"]}),
        ("/api/pricing", {"drug": "D001", "country": ["CN"], "page": 1, "per_page": 20}),
        ("/api/chart", {"drug": "D001", "country": ["CN"], "split_by_drug_type": "true"}),
        ("/api/country/CN/summary", {"drug_id": "D001", "year": 2024}),
        ("/api/country/CN/detail", {"drug_id": "D001", "year": 2024, "limit": 100}),
        ("/api/fx_rates", {}),
        ("/api/ppp_factors", {}),
    ]


def test_drug_price_export_posts_cross_country_payload_with_fx_ppp_options(
    tool_config: ToolConfig,
) -> None:
    client = FakeDashboardClient()

    result = DrugPriceExportCrossCountryTool(tool_config, client=client).execute(
        {
            "drug_id": "D001",
            "drug_label": "Atorvastatin",
            "countries": ["CN", "US"],
            "fx_mode": "ppp",
            "target_currency": "USD",
            "it_exf": True,
            "uk_paf": True,
            "price_kind": ["支付基准"],
        }
    )

    assert result.status == "success", result.error
    assert result.output["export"]["sheet_names"] == ["merged_data", "conversion_audit"]
    assert client.post_calls == [
        (
            "/api/export/cross-country",
            {
                "drugId": "D001",
                "drugLabel": "Atorvastatin",
                "countries": ["CN", "US"],
                "brands": [],
                "drugTypes": [],
                "provinces": [],
                "fxMode": "ppp",
                "targetCurrency": "INTL",
                "itExf": True,
                "ukPaf": True,
                "analyzeCombo": False,
                "splitByDrugType": False,
                "showCnAvg": False,
                "priceKindFilters": ["支付基准"],
                "specUnit": "",
                "dosageForm": "",
                "routeGroup": "",
            },
        )
    ]


def test_drug_price_maintenance_tools_delegate_to_bot002_runner(
    tool_config: ToolConfig,
) -> None:
    runner = FakeMaintenanceRunner()

    assert DrugPriceQueryWarehouseTool(tool_config, runner=runner).execute(
        {"sql": "SELECT COUNT(*) FROM Fact_Pricing", "limit": 5}
    ).output["query"]["row_count"] == 1
    assert DrugPriceInspectFreshnessTool(tool_config, runner=runner).execute({}).output["freshness"]["warehouse_exists"] is True
    assert DrugPriceRunPricingAdapterTool(tool_config, runner=runner).execute(
        {"country": "CN", "resolved_path": "/tmp/resolved.parquet"}
    ).output["pricing_adapter"]["unit_price_nonnull"] == 9
    assert DrugPriceMergeCountryTool(tool_config, runner=runner).execute(
        {"country": "CN", "priced_path": "/tmp/priced.parquet"}
    ).output["merge"]["fact_rows_replaced"] == 10

    assert runner.calls == [
        ("query_warehouse", {"sql": "SELECT COUNT(*) FROM Fact_Pricing", "limit": 5}),
        ("inspect_freshness", {}),
        ("run_pricing_adapter", {"country": "CN", "resolved_path": "/tmp/resolved.parquet"}),
        ("merge_country", {"country": "CN", "priced_path": "/tmp/priced.parquet"}),
    ]


def test_drug_price_query_rejects_mutating_sql_before_runner(
    tool_config: ToolConfig,
) -> None:
    runner = FakeMaintenanceRunner()

    result = DrugPriceQueryWarehouseTool(tool_config, runner=runner).execute(
        {"sql": "DELETE FROM Fact_Pricing", "limit": 5}
    )

    assert result.status == "failed"
    assert "Only SELECT / WITH / SHOW / DESCRIBE / PRAGMA" in (result.error or "")
    assert runner.calls == []


def test_drug_price_tools_register_with_expected_permissions_and_mcp_visibility(
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    runtime = HarnessRuntime(
        data_dir=str(tmp_path / "runtime-data"),
        api_config={},
        enable_resilience=False,
    )

    _register_drug_price_tools(runtime, tool_config)

    assert {cls.name for cls in DRUG_PRICE_TOOL_CLASSES} == EXPECTED_TOOL_NAMES
    assert set(runtime.registry.list_tools()) == EXPECTED_TOOL_NAMES
    for name in AUTO_TOOLS:
        assert runtime.registry.get_permission(name) == ToolPermission("auto")
    for name in NOTIFY_TOOLS:
        assert runtime.registry.get_permission(name) == ToolPermission("notify")
    for name in APPROVE_TOOLS:
        assert runtime.registry.get_permission(name) == ToolPermission("approve")

    server = MCPServer(runtime=runtime, bot_root=str(tmp_path), graceful_init=True)
    mcp_tool_names = {tool["name"] for tool in server._handle_tools_list({})["tools"]}
    assert EXPECTED_TOOL_NAMES.issubset(mcp_tool_names)
