"""19-tool MCP registry. Each entry: name -> (input_schema, handler).

Handlers translate MCP payloads into calls to bot003.db / analytics / viz.
Output paths are sanitised under SETTINGS.output_dir; data_path inputs are
restricted to the configured search dirs (output_dir + tests/fixtures).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

from bot003.analytics import stats
from bot003.config import SETTINGS
from bot003.db import queries as q
from bot003.viz import animated, dashboard, geo_map
from bot003.viz import policy_charts as pc

SAFE_NAME = re.compile(r"^[a-zA-Z0-9_\-./]+$")
ALLOWED_EXT = {".png", ".jpg", ".html", ".csv", ".gif", ".mp4", ".pdf"}


def _safe_output(filename: str, default_subdir: str) -> str:
    """Return an absolute path under SETTINGS.output_dir/<subdir>/<filename>.

    Rejects path traversal, disallowed extensions, and unsafe characters.
    """
    if not SAFE_NAME.match(filename):
        raise ValueError(f"Unsafe filename: {filename}")
    if Path(filename).suffix not in ALLOWED_EXT:
        raise ValueError(f"Disallowed extension: {filename}")
    out = (SETTINGS.output_dir / default_subdir / filename).resolve()
    base = SETTINGS.output_dir.resolve()
    if not str(out).startswith(str(base)):
        raise ValueError("Path traversal")
    out.parent.mkdir(parents=True, exist_ok=True)
    return str(out)


def _resolve_data_path(p: str) -> str:
    """Whitelist data_path: must live under one of SETTINGS.data_search_dirs."""
    rp = Path(p).resolve()
    for d in SETTINGS.data_search_dirs:
        if str(rp).startswith(str(Path(d).resolve())):
            return str(rp)
    raise ValueError(f"data_path outside search dirs: {p}")


# ---- Handler implementations ----


def h_query_bot002_db(args: dict) -> dict:
    return q.run_safe_query(args["sql"], limit=args.get("limit", 1000))


def h_list_drugs(args: dict) -> dict:
    return {
        "drugs": q.list_drugs(
            keyword=args.get("keyword"),
            atc_code=args.get("atc_code"),
            country=args.get("country"),
            limit=args.get("limit", 100),
        )
    }


def h_get_pricing_panel(args: dict) -> dict:
    return {
        "panel": q.get_pricing_panel(
            drug_id=args["drug_id"],
            countries=args["countries"],
            currency=args.get("currency", "USD"),
            apply_ppp=args.get("apply_ppp", False),
        )
    }


def h_its_chart(args: dict) -> dict:
    df = pd.read_csv(_resolve_data_path(args["data_path"]))
    out = _safe_output(args.get("output_filename", "its.png"), "charts")
    return pc.generate_its_chart(
        df,
        time_col=args["time_col"],
        outcome_col=args["outcome_col"],
        intervention_index=args["intervention_index"],
        output_path=out,
    )


def h_did_chart(args: dict) -> dict:
    df = pd.read_csv(_resolve_data_path(args["data_path"]))
    out = _safe_output(args.get("output_filename", "did.png"), "charts")
    return pc.generate_did_chart(
        df,
        treatment_col=args["treatment_col"],
        post_col=args["post_col"],
        outcome_col=args["outcome_col"],
        output_path=out,
    )


def h_forest(args: dict) -> dict:
    out = _safe_output(args.get("output_filename", "forest.png"), "charts")
    return pc.generate_forest_plot(args["studies"], output_path=out)


def h_sankey(args: dict) -> dict:
    fmt = args.get("format", "html")
    ext = ".html" if fmt == "html" else ".png"
    out = _safe_output(args.get("output_filename", f"sankey{ext}"), "charts")
    return pc.generate_sankey(args["nodes"], args["links"], format=fmt, output_path=out)


def h_radar(args: dict) -> dict:
    out = _safe_output(args.get("output_filename", "radar.png"), "charts")
    return pc.generate_radar_chart(args["categories"], args["series"], output_path=out)


def h_funnel(args: dict) -> dict:
    out = _safe_output(args.get("output_filename", "funnel.png"), "charts")
    return pc.generate_funnel_chart(args["stages"], output_path=out)


def h_waterfall(args: dict) -> dict:
    out = _safe_output(args.get("output_filename", "waterfall.png"), "charts")
    return pc.generate_waterfall(args["categories"], args["values"], output_path=out)


def h_lorenz(args: dict) -> dict:
    out = _safe_output(args.get("output_filename", "lorenz.png"), "charts")
    return pc.generate_lorenz_curve(args["values"], label=args.get("label"), output_path=out)


def h_china_map(args: dict) -> dict:
    out = _safe_output(args.get("output_filename", "china.png"), "maps")
    return geo_map.generate_china_map(
        args["province_data"],
        metric_label=args.get("metric_label", "Value"),
        output_path=out,
    )


def h_world_map(args: dict) -> dict:
    out = _safe_output(args.get("output_filename", "world.png"), "maps")
    return geo_map.generate_world_map(
        args["country_data"],
        metric_label=args.get("metric_label", "Value"),
        output_path=out,
    )


def h_animated(args: dict) -> dict:
    out = _safe_output(args.get("output_filename", "anim.gif"), "anim")
    return animated.generate_animated_chart(
        _resolve_data_path(args["data_path"]),
        args["time_col"],
        args["value_col"],
        series_col=args.get("series_col"),
        output_path=out,
    )


def h_bar_race(args: dict) -> dict:
    out = _safe_output(args.get("output_filename", "race.gif"), "anim")
    return animated.generate_bar_race(
        _resolve_data_path(args["data_path"]),
        args["time_col"],
        args["entity_col"],
        args["value_col"],
        top_n=args.get("top_n", 10),
        output_path=out,
    )


def h_analyze_csv(args: dict) -> dict:
    return stats.analyze_csv(
        _resolve_data_path(args["path"]),
        head_rows=args.get("head_rows", 5),
    )


def h_pivot_table(args: dict) -> dict:
    return stats.pivot_table(
        _resolve_data_path(args["path"]),
        index=args["index"],
        columns=args.get("columns"),
        values=args["values"],
        aggfunc=args.get("aggfunc", "mean"),
    )


def h_stat_test(args: dict) -> dict:
    return stats.statistical_test(
        _resolve_data_path(args["path"]),
        test_type=args["test_type"],
        cols=args["cols"],
    )


def h_dashboard(args: dict) -> dict:
    out = _safe_output(args.get("output_filename", "dashboard.html"), "dashboards")
    return dashboard.generate_dashboard(
        _resolve_data_path(args["data_path"]),
        args["layout"],
        title=args.get("title"),
        output_path=out,
    )


# ---- Registry: 19 entries ----

REGISTRY: dict[str, dict[str, Any]] = {
    "query_bot002_db": {
        "handler": h_query_bot002_db,
        "description": "Run a read-only SQL query (SELECT/CTE only) on BOT002 warehouse.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string"},
                "limit": {"type": "integer", "default": 1000},
            },
            "required": ["sql"],
        },
    },
    "list_drugs": {
        "handler": h_list_drugs,
        "description": "Search Dim_Drug with optional keyword/ATC/country filters.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {"type": "string"},
                "atc_code": {"type": "string"},
                "country": {"type": "string"},
                "limit": {"type": "integer", "default": 100},
            },
        },
    },
    "get_pricing_panel": {
        "handler": h_get_pricing_panel,
        "description": "Get cross-country pricing panel for a given drug.",
        "inputSchema": {
            "type": "object",
            "properties": {
                # Drug_ID is VARCHAR in BOT002; surface it as a string.
                "drug_id": {"type": "string"},
                "countries": {"type": "array", "items": {"type": "string"}},
                "currency": {"type": "string", "default": "USD"},
                "apply_ppp": {"type": "boolean", "default": False},
            },
            "required": ["drug_id", "countries"],
        },
    },
    # -- Policy charts (8) --
    "generate_its_chart": {
        "handler": h_its_chart,
        "description": "ITS chart",
        "inputSchema": {
            "type": "object",
            "properties": {
                "data_path": {"type": "string"},
                "time_col": {"type": "string"},
                "outcome_col": {"type": "string"},
                "intervention_index": {"type": "integer"},
                "output_filename": {"type": "string"},
            },
            "required": ["data_path", "time_col", "outcome_col", "intervention_index"],
        },
    },
    "generate_did_chart": {
        "handler": h_did_chart,
        "description": "DID chart",
        "inputSchema": {
            "type": "object",
            "properties": {
                "data_path": {"type": "string"},
                "treatment_col": {"type": "string"},
                "post_col": {"type": "string"},
                "outcome_col": {"type": "string"},
                "output_filename": {"type": "string"},
            },
            "required": ["data_path", "treatment_col", "post_col", "outcome_col"],
        },
    },
    "generate_forest_plot": {
        "handler": h_forest,
        "description": "Forest plot for meta-analysis",
        "inputSchema": {
            "type": "object",
            "properties": {
                "studies": {"type": "array"},
                "output_filename": {"type": "string"},
            },
            "required": ["studies"],
        },
    },
    "generate_sankey": {
        "handler": h_sankey,
        "description": "Sankey diagram",
        "inputSchema": {
            "type": "object",
            "properties": {
                "nodes": {"type": "array"},
                "links": {"type": "array"},
                "format": {"type": "string", "enum": ["html", "png"], "default": "html"},
                "output_filename": {"type": "string"},
            },
            "required": ["nodes", "links"],
        },
    },
    "generate_radar_chart": {
        "handler": h_radar,
        "description": "Radar chart",
        "inputSchema": {
            "type": "object",
            "properties": {
                "categories": {"type": "array"},
                "series": {"type": "array"},
                "output_filename": {"type": "string"},
            },
            "required": ["categories", "series"],
        },
    },
    "generate_funnel_chart": {
        "handler": h_funnel,
        "description": "Funnel chart",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stages": {"type": "array"},
                "output_filename": {"type": "string"},
            },
            "required": ["stages"],
        },
    },
    "generate_waterfall": {
        "handler": h_waterfall,
        "description": "Waterfall chart",
        "inputSchema": {
            "type": "object",
            "properties": {
                "categories": {"type": "array"},
                "values": {"type": "array"},
                "output_filename": {"type": "string"},
            },
            "required": ["categories", "values"],
        },
    },
    "generate_lorenz_curve": {
        "handler": h_lorenz,
        "description": "Lorenz curve + Gini",
        "inputSchema": {
            "type": "object",
            "properties": {
                "values": {"type": "array"},
                "label": {"type": "string"},
                "output_filename": {"type": "string"},
            },
            "required": ["values"],
        },
    },
    # -- Geo (2) --
    "generate_china_map": {
        "handler": h_china_map,
        "description": "China province heatmap",
        "inputSchema": {
            "type": "object",
            "properties": {
                "province_data": {"type": "object"},
                "metric_label": {"type": "string"},
                "output_filename": {"type": "string"},
            },
            "required": ["province_data"],
        },
    },
    "generate_world_map": {
        "handler": h_world_map,
        "description": "World country heatmap",
        "inputSchema": {
            "type": "object",
            "properties": {
                "country_data": {"type": "object"},
                "metric_label": {"type": "string"},
                "output_filename": {"type": "string"},
            },
            "required": ["country_data"],
        },
    },
    # -- Animated (2) --
    "generate_animated_chart": {
        "handler": h_animated,
        "description": "Animated time-series chart",
        "inputSchema": {
            "type": "object",
            "properties": {
                "data_path": {"type": "string"},
                "time_col": {"type": "string"},
                "value_col": {"type": "string"},
                "series_col": {"type": "string"},
                "output_filename": {"type": "string"},
            },
            "required": ["data_path", "time_col", "value_col"],
        },
    },
    "generate_bar_race": {
        "handler": h_bar_race,
        "description": "Bar race chart",
        "inputSchema": {
            "type": "object",
            "properties": {
                "data_path": {"type": "string"},
                "time_col": {"type": "string"},
                "entity_col": {"type": "string"},
                "value_col": {"type": "string"},
                "top_n": {"type": "integer", "default": 10},
                "output_filename": {"type": "string"},
            },
            "required": ["data_path", "time_col", "entity_col", "value_col"],
        },
    },
    # -- Stats (3) --
    "analyze_csv": {
        "handler": h_analyze_csv,
        "description": "CSV structure overview",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "head_rows": {"type": "integer", "default": 5},
            },
            "required": ["path"],
        },
    },
    "pivot_table": {
        "handler": h_pivot_table,
        "description": "Pivot table aggregation",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "index": {"type": "string"},
                "columns": {"type": "string"},
                "values": {"type": "string"},
                "aggfunc": {"type": "string", "default": "mean"},
            },
            "required": ["path", "index", "values"],
        },
    },
    "statistical_test": {
        "handler": h_stat_test,
        "description": "t-test / corr / chi2",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "test_type": {"type": "string", "enum": ["t-test", "corr", "chi2"]},
                "cols": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["path", "test_type", "cols"],
        },
    },
    # -- Dashboard (1) --
    "generate_dashboard": {
        "handler": h_dashboard,
        "description": "HTML dashboard",
        "inputSchema": {
            "type": "object",
            "properties": {
                "data_path": {"type": "string"},
                "layout": {"type": "array"},
                "title": {"type": "string"},
                "output_filename": {"type": "string"},
            },
            "required": ["data_path", "layout"],
        },
    },
}

assert len(REGISTRY) == 19, f"Registry must have exactly 19 tools, has {len(REGISTRY)}"


def list_tools_payload() -> list[dict]:
    return [
        {"name": n, "description": v["description"], "inputSchema": v["inputSchema"]}
        for n, v in REGISTRY.items()
    ]


def call_tool(name: str, arguments: dict) -> dict:
    if name not in REGISTRY:
        return {"error": f"Unknown tool: {name}", "error_type": "unknown_tool"}
    try:
        return REGISTRY[name]["handler"](arguments or {})
    except Exception as e:
        return {"error": str(e), "error_type": type(e).__name__}
