"""BOT003/BOT002 cross-country drug price database tools for BOT100."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool
from .config import ToolConfig

DEFAULT_DASHBOARD_BASE_URL = "http://127.0.0.1:5001"
DEFAULT_MAX_CHARS = 40000
MAX_CHARS_HARD_LIMIT = 160000
DEFAULT_LIMIT = 1000
MAX_SQL_LEN = 32 * 1024
MAX_SQL_LIMIT = 100_000

VALID_COUNTRIES = {
    "AU",
    "CN",
    "DE",
    "FR",
    "IT",
    "JP",
    "KR",
    "TW",
    "UK",
    "US",
    "US_NADAC",
    "CA_BC",
}

_ALLOWED_SQL_LEADS = ("SELECT", "WITH", "SHOW", "DESCRIBE", "PRAGMA")
_DENIED_SQL_WORDS = (
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "CREATE",
    "ATTACH",
    "DETACH",
    "COPY",
    "TRUNCATE",
    "REPLACE",
    "MERGE",
    "VACUUM",
)


class DrugPriceDashboardClient:
    """Small JSON HTTP client for BOT003 dashboard endpoints."""

    def __init__(self, base_url: str | None = None, timeout: float = 30.0) -> None:
        self.base_url = (
            base_url or os.getenv("BOT003_DASHBOARD_BASE_URL") or DEFAULT_DASHBOARD_BASE_URL
        ).rstrip("/")
        self.timeout = timeout

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._request("GET", path, params=params)

    def post(self, path: str, json_payload: dict[str, Any] | None = None) -> Any:
        return self._request("POST", path, json_payload=json_payload)

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_payload: dict[str, Any] | None = None,
    ) -> Any:
        if not path.startswith("/"):
            path = f"/{path}"
        query = ""
        if params:
            clean_params = {
                key: value
                for key, value in params.items()
                if value not in (None, "", [])
            }
            query = f"?{urlencode(clean_params, doseq=True)}" if clean_params else ""
        body = None
        headers = {"Accept": "application/json"}
        if json_payload is not None:
            body = json.dumps(json_payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        token = os.getenv("BOT003_API_TOKEN", "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = Request(
            f"{self.base_url}{path}{query}",
            data=body,
            headers=headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:  # noqa: S310 - local/dev API
                raw = response.read().decode("utf-8")
        except HTTPError as exc:
            body_text = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"BOT003 {method} {path} failed: HTTP {exc.code} {body_text[:500]}") from exc
        except URLError as exc:
            raise RuntimeError(f"BOT003 {method} {path} failed: {exc.reason}") from exc
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"BOT003 {method} {path} returned non-JSON response") from exc


def _run_coroutine_sync(coro):
    """Run a coroutine from sync tool code, including inside an active loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    box: dict[str, Any] = {}

    def _target() -> None:
        try:
            box["result"] = asyncio.run(coro)
        except BaseException as exc:  # noqa: BLE001 - re-raised in caller thread
            box["error"] = exc

    thread = threading.Thread(target=_target, daemon=True)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box.get("result")


class Bot002MaintenanceRunner:
    """Adapter over BOT002's existing MCP implementation functions."""

    def __init__(self, config: ToolConfig) -> None:
        self.config = config
        bot100_root = Path(config.bot_root).resolve()
        bot003_root = bot100_root.parents[1]
        self.bot003_root = bot003_root
        self.bot002_src = bot003_root / "backend" / "bot002" / "src"
        self.bot003_src = bot003_root / "src"
        self.python = self._resolve_python()
        for path in (self.bot002_src, self.bot003_src):
            spath = str(path)
            if spath not in sys.path:
                sys.path.insert(0, spath)

    def _resolve_python(self) -> str:
        for raw in (
            os.getenv("BOT002_PYTHON"),
            os.getenv("BOT003_PYTHON"),
            str(self.bot003_root / ".venv" / "bin" / "python"),
            self.config.venv_python,
            sys.executable,
        ):
            if raw and Path(raw).exists():
                return str(Path(raw))
        return sys.executable

    def _call(self, module_name: str, function_name: str, **kwargs: Any) -> dict[str, Any]:
        try:
            module = __import__(module_name, fromlist=[function_name])
            function = getattr(module, function_name)
            return _run_coroutine_sync(function(**kwargs))
        except ModuleNotFoundError:
            return self._call_subprocess(module_name, function_name, **kwargs)

    def _call_subprocess(
        self,
        module_name: str,
        function_name: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        script = """
import asyncio
import importlib
import json
import sys

bot002_src, bot003_src, module_name, function_name, payload = sys.argv[1:6]
for path in (bot002_src, bot003_src):
    if path and path not in sys.path:
        sys.path.insert(0, path)

module = importlib.import_module(module_name)
function = getattr(module, function_name)
result = asyncio.run(function(**json.loads(payload)))
print(json.dumps({"ok": True, "result": result}, ensure_ascii=False, default=str))
"""
        payload = json.dumps(kwargs, ensure_ascii=False)
        env = os.environ.copy()
        pythonpath = [str(self.bot002_src), str(self.bot003_src)]
        if env.get("PYTHONPATH"):
            pythonpath.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(pythonpath)
        proc = subprocess.run(
            [
                self.python,
                "-c",
                script,
                str(self.bot002_src),
                str(self.bot003_src),
                module_name,
                function_name,
                payload,
            ],
            cwd=str(self.bot003_root),
            env=env,
            capture_output=True,
            text=True,
            timeout=900,
        )
        if proc.returncode != 0:
            stderr = (proc.stderr or "").strip()[-1500:]
            stdout = (proc.stdout or "").strip()[-500:]
            raise RuntimeError(f"BOT002 subprocess failed: {stderr or stdout or proc.returncode}")
        lines = [line for line in (proc.stdout or "").splitlines() if line.strip()]
        if not lines:
            return {}
        data = json.loads(lines[-1])
        return data.get("result", data)

    def query_warehouse(self, *, sql: str, limit: int) -> dict[str, Any]:
        return self._call("bot002.mcp.tools.query", "_query_impl", sql=sql, limit=limit)

    def inspect_freshness(self) -> dict[str, Any]:
        return self._call("bot002.mcp.tools.freshness", "_inspect_freshness_impl")

    def validate_contract(
        self,
        *,
        db_path: str | None = None,
        baselines_path: str | None = None,
    ) -> dict[str, Any]:
        return self._call(
            "bot002.mcp.tools.validate",
            "_validate_impl",
            db_path=db_path,
            baselines_path=baselines_path,
        )

    def sync_snapshot(
        self,
        *,
        countries: list[str] | None = None,
        source_root: str | None = None,
    ) -> dict[str, Any]:
        return self._call(
            "bot002.mcp.tools.sync",
            "_sync_impl",
            countries=countries,
            source_root=source_root,
        )

    def run_resolver(self, *, country: str, raw_path: str | None = None) -> dict[str, Any]:
        return self._call(
            "bot002.mcp.tools.resolver",
            "_run_resolver_impl",
            country=country,
            snapshot_id=raw_path,
        )

    def run_pricing_adapter(
        self,
        *,
        country: str,
        resolved_path: str | None = None,
    ) -> dict[str, Any]:
        return self._call(
            "bot002.mcp.tools.pricing",
            "_run_pricing_impl",
            country=country,
            resolved_path=resolved_path,
        )

    def merge_country(self, *, country: str, priced_path: str | None = None) -> dict[str, Any]:
        return self._call(
            "bot002.mcp.tools.warehouse",
            "_merge_country_impl",
            country=country,
            priced_path=priced_path,
        )

    def bootstrap_warehouse(
        self,
        *,
        confirm: str,
        source: str | None = None,
    ) -> dict[str, Any]:
        return self._call(
            "bot002.mcp.tools.warehouse",
            "_bootstrap_impl",
            confirm=confirm,
            source=source,
        )


def _safe_int(
    payload: dict[str, Any],
    key: str,
    *,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    try:
        value = int(payload.get(key, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _as_list(value: Any) -> list[Any]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return value
    return [value]


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    return bool(value)


def _country(payload: dict[str, Any]) -> str | None:
    raw = payload.get("country")
    if not isinstance(raw, str) or not raw.strip():
        return None
    country = raw.strip().upper()
    return country if country in VALID_COUNTRIES else None


def _params(payload: dict[str, Any], *, include_paging: bool = False, include_split: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    drug = payload.get("drug") or payload.get("drug_id")
    if drug:
        out["drug"] = drug
    for source, target in (
        ("country", "country"),
        ("countries", "country"),
        ("brand", "brand"),
        ("brands", "brand"),
        ("drug_type", "drug_type"),
        ("drug_types", "drug_type"),
        ("province", "province"),
        ("provinces", "province"),
        ("price_kind", "price_kind"),
        ("price_kinds", "price_kind"),
        ("priceKindFilters", "price_kind"),
    ):
        values = _as_list(payload.get(source))
        if values:
            out[target] = values
    for source, target in (
        ("spec_unit", "spec_unit"),
        ("dosage_form", "dosage_form"),
        ("route_group", "route_group"),
        ("quote_unit", "quote_unit"),
        ("normalization_strategy", "normalization_strategy"),
    ):
        value = payload.get(source)
        if value:
            out[target] = value
    opts = []
    if _truthy(payload.get("it_exf")):
        opts.append("it_exf")
    if _truthy(payload.get("uk_paf")):
        opts.append("uk_paf")
    if opts:
        out["opt"] = opts
    if _truthy(payload.get("analyze_combo")):
        out["analyze_combo"] = "true"
    if include_split and _truthy(payload.get("split_by_drug_type")):
        out["split_by_drug_type"] = "true"
    if include_paging:
        out["page"] = _safe_int(payload, "page", default=1, minimum=1, maximum=10_000)
        out["per_page"] = _safe_int(payload, "per_page", default=30, minimum=1, maximum=500)
    return out


def _limit_chars(data: Any, max_chars: int) -> tuple[Any, bool, int]:
    text = json.dumps(data, ensure_ascii=False)
    if len(text) <= max_chars:
        return data, False, len(text)
    return {"truncated_json": text[:max_chars], "original_json_chars": len(text)}, True, max_chars


def _check_sql(sql: str) -> None:
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("sql must be a non-empty string")
    if len(sql) > MAX_SQL_LEN:
        raise ValueError(f"SQL too long: {len(sql)} > {MAX_SQL_LEN}")
    stripped = sql.lstrip().upper()
    if not stripped.startswith(_ALLOWED_SQL_LEADS):
        raise ValueError("Only SELECT / WITH / SHOW / DESCRIBE / PRAGMA statements allowed")
    tokens = set(stripped.replace(";", " ").replace("(", " ").split())
    denied = sorted(word for word in _DENIED_SQL_WORDS if word in tokens)
    if denied:
        raise ValueError("Forbidden keyword in SQL (mutations disallowed): " + ", ".join(denied))


class _DrugPriceTool(BaseTool):
    input_schema: dict[str, Any] = {}

    def __init__(
        self,
        config: ToolConfig,
        *,
        client: Any | None = None,
        runner: Any | None = None,
    ) -> None:
        self.config = config
        self.client = client or DrugPriceDashboardClient()
        self.runner = runner or Bot002MaintenanceRunner(config)

    def _success(self, output: dict[str, Any], start: float) -> ToolExecutionResult:
        return ToolExecutionResult(
            tool_name=self.name,
            status="success",
            output=output,
            duration_ms=int((time.time() - start) * 1000),
        )

    def _failed(self, error: str, start: float) -> ToolExecutionResult:
        return ToolExecutionResult(
            tool_name=self.name,
            status="failed",
            error=error,
            duration_ms=int((time.time() - start) * 1000),
        )

    def _api_output(
        self,
        key: str,
        data: Any,
        payload: dict[str, Any],
        start: float,
    ) -> ToolExecutionResult:
        max_chars = _safe_int(
            payload,
            "max_chars",
            default=DEFAULT_MAX_CHARS,
            minimum=2000,
            maximum=MAX_CHARS_HARD_LIMIT,
        )
        limited, truncated, estimated = _limit_chars(data, max_chars)
        return self._success(
            {
                "source": "bot003_dashboard_api",
                "bot003_base_url": getattr(self.client, "base_url", ""),
                key: limited,
                "truncated": truncated,
                "estimated_json_chars": estimated,
            },
            start,
        )


class DrugPriceSearchDrugsTool(_DrugPriceTool):
    name = "drug_price_search_drugs"
    description = "Search BOT003 Dim_Drug through /api/search."
    input_schema = {
        "query": {"type": "string", "required": True},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        query = str(payload.get("query") or payload.get("q") or "").strip()
        if not query:
            return self._failed("Missing required param: query", start)
        try:
            return self._api_output("items", self.client.get("/api/search", {"q": query}), payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceGetDrugMetaTool(_DrugPriceTool):
    name = "drug_price_get_drug_meta"
    description = "Read BOT003 drug metadata and country coverage through /api/drug/{drug_id}."
    input_schema = {"drug_id": {"type": "string", "required": True}, "max_chars": {"type": "integer"}}

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        drug_id = str(payload.get("drug_id") or "").strip()
        if not drug_id:
            return self._failed("Missing required param: drug_id", start)
        try:
            data = self.client.get(f"/api/drug/{quote(drug_id, safe='')}")
            return self._api_output("drug", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceGetFiltersTool(_DrugPriceTool):
    name = "drug_price_get_filters"
    description = "Read Cross-Country Comparator cascading filters through /api/filters."
    input_schema = {
        "drug": {"type": "string"},
        "drug_id": {"type": "string"},
        "country": {"type": "array", "items": {"type": "string"}},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        try:
            data = self.client.get("/api/filters", _params(payload))
            return self._api_output("filters", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceGetPricingTool(_DrugPriceTool):
    name = "drug_price_get_pricing"
    description = "Read paginated cross-country pricing rows through /api/pricing."
    input_schema = {
        "drug": {"type": "string"},
        "drug_id": {"type": "string"},
        "country": {"type": "array", "items": {"type": "string"}},
        "page": {"type": "integer"},
        "per_page": {"type": "integer"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        try:
            data = self.client.get("/api/pricing", _params(payload, include_paging=True))
            return self._api_output("pricing", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceGetChartTool(_DrugPriceTool):
    name = "drug_price_get_chart"
    description = "Read cross-country time-series chart data through /api/chart."
    input_schema = {
        "drug": {"type": "string"},
        "drug_id": {"type": "string"},
        "country": {"type": "array", "items": {"type": "string"}},
        "split_by_drug_type": {"type": "boolean"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        try:
            data = self.client.get("/api/chart", _params(payload, include_split=True))
            return self._api_output("chart", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceGetCountrySummaryTool(_DrugPriceTool):
    name = "drug_price_get_country_summary"
    description = "Read per-country summary endpoint, e.g. /api/country/CN/summary."
    input_schema = {
        "country": {"type": "string", "required": True},
        "drug_id": {"type": "string", "required": True},
        "year": {"type": "integer"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        country = _country(payload)
        drug_id = str(payload.get("drug_id") or "").strip()
        if not country:
            return self._failed("Missing or invalid required param: country", start)
        if not drug_id:
            return self._failed("Missing required param: drug_id", start)
        try:
            year = _safe_int(payload, "year", default=2024, minimum=1990, maximum=2100)
            data = self.client.get(f"/api/country/{quote(country, safe='')}/summary", {"drug_id": drug_id, "year": year})
            return self._api_output("summary", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceGetCountryDetailTool(_DrugPriceTool):
    name = "drug_price_get_country_detail"
    description = "Read per-country joined detail rows through /api/country/{country}/detail."
    input_schema = {
        "country": {"type": "string", "required": True},
        "drug_id": {"type": "string", "required": True},
        "year": {"type": "integer"},
        "limit": {"type": "integer"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        country = _country(payload)
        drug_id = str(payload.get("drug_id") or "").strip()
        if not country:
            return self._failed("Missing or invalid required param: country", start)
        if not drug_id:
            return self._failed("Missing required param: drug_id", start)
        try:
            params = {
                "drug_id": drug_id,
                "year": _safe_int(payload, "year", default=2024, minimum=1990, maximum=2100),
                "limit": _safe_int(payload, "limit", default=200, minimum=1, maximum=1000),
            }
            data = self.client.get(f"/api/country/{quote(country, safe='')}/detail", params)
            return self._api_output("detail", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceGetFxRatesTool(_DrugPriceTool):
    name = "drug_price_get_fx_rates"
    description = "Read BOT003 FX rates used by the Cross-Country Comparator through /api/fx_rates."
    input_schema = {"max_chars": {"type": "integer"}}

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        try:
            return self._api_output("fx_rates", self.client.get("/api/fx_rates"), payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceGetPppFactorsTool(_DrugPriceTool):
    name = "drug_price_get_ppp_factors"
    description = "Read BOT003 PPP factors used by the Cross-Country Comparator through /api/ppp_factors."
    input_schema = {"max_chars": {"type": "integer"}}

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        try:
            return self._api_output("ppp_factors", self.client.get("/api/ppp_factors"), payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceGetPivotTool(_DrugPriceTool):
    name = "drug_price_get_pivot"
    description = "Read BOT003 pivot aggregation through /api/pivot."
    input_schema = {
        "row_dim": {"type": "string"},
        "col_dim": {"type": "string"},
        "metric": {"type": "string"},
        "countries": {"type": "string"},
        "year": {"type": "integer"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        params = {
            "row_dim": payload.get("row_dim") or "Country",
            "col_dim": payload.get("col_dim") or "Drug_Type",
            "metric": payload.get("metric") or "count",
            "countries": payload.get("countries"),
            "year": payload.get("year"),
        }
        try:
            return self._api_output("pivot", self.client.get("/api/pivot", params), payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceExplorerSchemaTool(_DrugPriceTool):
    name = "drug_price_explorer_schema"
    description = "Read country explorer schema through /api/explorer/schema."
    input_schema = {"country": {"type": "string", "required": True}, "max_chars": {"type": "integer"}}

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        country = _country(payload)
        if not country:
            return self._failed("Missing or invalid required param: country", start)
        try:
            return self._api_output("schema", self.client.get("/api/explorer/schema", {"country": country}), payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceExplorerBrowseTool(_DrugPriceTool):
    name = "drug_price_explorer_browse"
    description = "Read paginated country explorer rows through /api/explorer/browse."
    input_schema = {
        "country": {"type": "string", "required": True},
        "page": {"type": "integer"},
        "page_size": {"type": "integer"},
        "sort_col": {"type": "string"},
        "sort_dir": {"type": "string"},
        "search": {"type": "string"},
        "drug_type": {"type": "string"},
        "dosage_form": {"type": "string"},
        "year": {"type": "integer"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        country = _country(payload)
        if not country:
            return self._failed("Missing or invalid required param: country", start)
        params = {
            "country": country,
            "page": _safe_int(payload, "page", default=0, minimum=0, maximum=100_000),
            "page_size": _safe_int(payload, "page_size", default=50, minimum=1, maximum=200),
            "sort_col": payload.get("sort_col") or "Unit_Price_Raw",
            "sort_dir": payload.get("sort_dir") or "desc",
            "search": payload.get("search"),
            "drug_type": payload.get("drug_type"),
            "dosage_form": payload.get("dosage_form"),
            "year": payload.get("year"),
        }
        try:
            return self._api_output("browse", self.client.get("/api/explorer/browse", params), payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceQueryWarehouseTool(_DrugPriceTool):
    name = "drug_price_query_warehouse"
    description = "Run a guarded read-only SQL query against BOT002/BOT003 drug price warehouse."
    input_schema = {
        "sql": {"type": "string", "required": True},
        "limit": {"type": "integer"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        sql = payload.get("sql")
        try:
            _check_sql(sql)
            limit = _safe_int(payload, "limit", default=DEFAULT_LIMIT, minimum=1, maximum=MAX_SQL_LIMIT)
            data = self.runner.query_warehouse(sql=sql, limit=limit)
            return self._api_output("query", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceInspectFreshnessTool(_DrugPriceTool):
    name = "drug_price_inspect_freshness"
    description = "Inspect BOT002/BOT003 warehouse freshness, per-country staging mtimes, and table counts."
    input_schema = {"max_chars": {"type": "integer"}}

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        try:
            return self._api_output("freshness", self.runner.inspect_freshness(), payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceValidateContractTool(_DrugPriceTool):
    name = "drug_price_validate_contract"
    description = "Run BOT002 warehouse contract validators for schema, row counts, constraints, baselines, and cross-country checks."
    input_schema = {
        "db_path": {"type": "string"},
        "baselines_path": {"type": "string"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        try:
            data = self.runner.validate_contract(
                db_path=payload.get("db_path"),
                baselines_path=payload.get("baselines_path"),
            )
            return self._api_output("validation", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceExportCrossCountryTool(_DrugPriceTool):
    name = "drug_price_export_cross_country"
    description = "Export Cross-Country Comparator evidence XLSX through /api/export/cross-country."
    input_schema = {
        "drug_id": {"type": "string", "required": True},
        "drug_label": {"type": "string"},
        "countries": {"type": "array", "items": {"type": "string"}},
        "brands": {"type": "array", "items": {"type": "string"}},
        "drug_types": {"type": "array", "items": {"type": "string"}},
        "provinces": {"type": "array", "items": {"type": "string"}},
        "fx_mode": {"type": "string", "description": "raw, historical, latest, or ppp"},
        "target_currency": {"type": "string"},
        "it_exf": {"type": "boolean"},
        "uk_paf": {"type": "boolean"},
        "analyze_combo": {"type": "boolean"},
        "split_by_drug_type": {"type": "boolean"},
        "show_cn_avg": {"type": "boolean"},
        "price_kind": {"type": "array", "items": {"type": "string"}},
        "spec_unit": {"type": "string"},
        "dosage_form": {"type": "string"},
        "route_group": {"type": "string"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        drug_id = str(payload.get("drug_id") or "").strip()
        if not drug_id:
            return self._failed("Missing required param: drug_id", start)
        fx_mode = str(payload.get("fx_mode") or "raw")
        target_currency = str(payload.get("target_currency") or "USD")
        if fx_mode == "ppp":
            target_currency = "INTL"
        body = {
            "drugId": drug_id,
            "drugLabel": payload.get("drug_label") or "",
            "countries": _as_list(payload.get("countries")),
            "brands": _as_list(payload.get("brands")),
            "drugTypes": _as_list(payload.get("drug_types")),
            "provinces": _as_list(payload.get("provinces")),
            "fxMode": fx_mode,
            "targetCurrency": target_currency,
            "itExf": _truthy(payload.get("it_exf")),
            "ukPaf": _truthy(payload.get("uk_paf")),
            "analyzeCombo": _truthy(payload.get("analyze_combo")),
            "splitByDrugType": _truthy(payload.get("split_by_drug_type")),
            "showCnAvg": _truthy(payload.get("show_cn_avg")),
            "priceKindFilters": _as_list(payload.get("price_kind")),
            "specUnit": payload.get("spec_unit") or "",
            "dosageForm": payload.get("dosage_form") or "",
            "routeGroup": payload.get("route_group") or "",
        }
        try:
            return self._api_output("export", self.client.post("/api/export/cross-country", body), payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceSyncSnapshotTool(_DrugPriceTool):
    name = "drug_price_sync_snapshot"
    description = "Sync BOT001 washed CSVs into a BOT002 raw snapshot for selected countries."
    input_schema = {
        "countries": {"type": "array", "items": {"type": "string"}},
        "source_root": {"type": "string"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        try:
            data = self.runner.sync_snapshot(
                countries=[str(c).upper() for c in _as_list(payload.get("countries"))] or None,
                source_root=payload.get("source_root"),
            )
            return self._api_output("snapshot", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceRunResolverTool(_DrugPriceTool):
    name = "drug_price_run_resolver"
    description = "Run BOT002 country resolver from raw snapshot into resolved staging parquet."
    input_schema = {
        "country": {"type": "string", "required": True},
        "snapshot_id": {"type": "string"},
        "raw_path": {"type": "string", "description": "Alias for snapshot_id."},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        country = _country(payload)
        if not country:
            return self._failed("Missing or invalid required param: country", start)
        try:
            data = self.runner.run_resolver(
                country=country,
                raw_path=payload.get("snapshot_id") or payload.get("raw_path"),
            )
            return self._api_output("resolver", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceRunPricingAdapterTool(_DrugPriceTool):
    name = "drug_price_run_pricing_adapter"
    description = "Run BOT002 country pricing adapter from resolved staging parquet into priced staging parquet."
    input_schema = {
        "country": {"type": "string", "required": True},
        "resolved_path": {"type": "string"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        country = _country(payload)
        if not country:
            return self._failed("Missing or invalid required param: country", start)
        try:
            data = self.runner.run_pricing_adapter(
                country=country,
                resolved_path=payload.get("resolved_path"),
            )
            return self._api_output("pricing_adapter", data, payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceMergeCountryTool(_DrugPriceTool):
    name = "drug_price_merge_country"
    description = "Replace one country's warehouse Fact_Pricing and Detail rows transactionally. Requires approval."
    input_schema = {
        "country": {"type": "string", "required": True},
        "priced_path": {"type": "string"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        country = _country(payload)
        if not country:
            return self._failed("Missing or invalid required param: country", start)
        try:
            return self._api_output("merge", self.runner.merge_country(country=country, priced_path=payload.get("priced_path")), payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


class DrugPriceBootstrapWarehouseTool(_DrugPriceTool):
    name = "drug_price_bootstrap_warehouse"
    description = "Rebuild BOT002/BOT003 primary warehouse from baseline. Destructive and requires approval plus confirm='REBUILD_ALL'."
    input_schema = {
        "confirm": {"type": "string", "required": True},
        "source": {"type": "string"},
        "max_chars": {"type": "integer"},
    }

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        start = time.time()
        confirm = str(payload.get("confirm") or "")
        if confirm != "REBUILD_ALL":
            return self._failed("bootstrap requires confirm='REBUILD_ALL'", start)
        try:
            return self._api_output("bootstrap", self.runner.bootstrap_warehouse(confirm=confirm, source=payload.get("source")), payload, start)
        except Exception as exc:  # noqa: BLE001
            return self._failed(str(exc), start)


DRUG_PRICE_TOOL_CLASSES = [
    DrugPriceSearchDrugsTool,
    DrugPriceGetDrugMetaTool,
    DrugPriceGetFiltersTool,
    DrugPriceGetPricingTool,
    DrugPriceGetChartTool,
    DrugPriceGetCountrySummaryTool,
    DrugPriceGetCountryDetailTool,
    DrugPriceGetFxRatesTool,
    DrugPriceGetPppFactorsTool,
    DrugPriceGetPivotTool,
    DrugPriceExplorerSchemaTool,
    DrugPriceExplorerBrowseTool,
    DrugPriceQueryWarehouseTool,
    DrugPriceInspectFreshnessTool,
    DrugPriceValidateContractTool,
    DrugPriceExportCrossCountryTool,
    DrugPriceSyncSnapshotTool,
    DrugPriceRunResolverTool,
    DrugPriceRunPricingAdapterTool,
    DrugPriceMergeCountryTool,
    DrugPriceBootstrapWarehouseTool,
]

DRUG_PRICE_TOOL_PERMISSIONS = {
    "drug_price_export_cross_country": "notify",
    "drug_price_sync_snapshot": "notify",
    "drug_price_run_resolver": "notify",
    "drug_price_run_pricing_adapter": "notify",
    "drug_price_merge_country": "approve",
    "drug_price_bootstrap_warehouse": "approve",
}
