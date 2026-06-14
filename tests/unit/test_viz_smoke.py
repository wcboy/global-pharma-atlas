"""Smoke tests for the viz package.

Each test calls one chart/map/dashboard function with the simplest valid
input and asserts that the expected output file exists and is non-trivial.
These tests verify wiring only — semantic correctness belongs elsewhere.
"""

from __future__ import annotations

import pandas as pd
import pytest


@pytest.fixture
def out_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT003_OUTPUT_DIR", str(tmp_path))
    import importlib

    import bot003.config

    importlib.reload(bot003.config)
    return tmp_path


def test_its_chart_smoke(out_dir):
    from bot003.viz.policy_charts import generate_its_chart

    df = pd.DataFrame({"t": list(range(20)), "y": list(range(20))})
    generate_its_chart(
        df,
        time_col="t",
        outcome_col="y",
        intervention_index=10,
        output_path=str(out_dir / "its.png"),
    )
    assert (out_dir / "its.png").exists()
    assert (out_dir / "its.png").stat().st_size > 1000


def test_did_chart_smoke(out_dir):
    from bot003.viz.policy_charts import generate_did_chart

    df = pd.DataFrame(
        {
            "treatment": [0, 0, 0, 1, 1, 1],
            "post": [0, 1, 0, 0, 1, 1],
            "outcome": [1, 2, 3, 4, 5, 6],
        }
    )
    generate_did_chart(df, "treatment", "post", "outcome", output_path=str(out_dir / "did.png"))
    assert (out_dir / "did.png").stat().st_size > 1000


def test_forest_plot_smoke(out_dir):
    from bot003.viz.policy_charts import generate_forest_plot

    studies = [
        {"name": f"S{i}", "effect": 0.1 * i, "ci_low": -0.1, "ci_high": 0.1 * i + 0.1}
        for i in range(5)
    ]
    generate_forest_plot(studies, output_path=str(out_dir / "forest.png"))
    assert (out_dir / "forest.png").stat().st_size > 1000


def test_sankey_html_smoke(out_dir):
    from bot003.viz.policy_charts import generate_sankey

    nodes = ["A", "B", "C"]
    links = [
        {"source": 0, "target": 1, "value": 5},
        {"source": 1, "target": 2, "value": 3},
    ]
    generate_sankey(nodes, links, format="html", output_path=str(out_dir / "sk.html"))
    assert (out_dir / "sk.html").stat().st_size > 1000


def test_sankey_png_smoke(out_dir):
    from bot003.viz.policy_charts import generate_sankey

    generate_sankey(
        ["A", "B"],
        [{"source": 0, "target": 1, "value": 1}],
        format="png",
        output_path=str(out_dir / "sk.png"),
    )
    assert (out_dir / "sk.png").stat().st_size > 1000


def test_radar_chart_smoke(out_dir):
    from bot003.viz.policy_charts import generate_radar_chart

    generate_radar_chart(
        categories=["A", "B", "C"],
        series=[{"name": "X", "values": [1, 2, 3]}],
        output_path=str(out_dir / "radar.png"),
    )
    assert (out_dir / "radar.png").stat().st_size > 1000


def test_funnel_chart_smoke(out_dir):
    from bot003.viz.policy_charts import generate_funnel_chart

    generate_funnel_chart(
        stages=[{"label": "a", "value": 100}, {"label": "b", "value": 50}],
        output_path=str(out_dir / "funnel.png"),
    )
    assert (out_dir / "funnel.png").stat().st_size > 1000


def test_waterfall_smoke(out_dir):
    from bot003.viz.policy_charts import generate_waterfall

    generate_waterfall(
        categories=["a", "b", "c"], values=[10, -3, 5], output_path=str(out_dir / "wf.png")
    )
    assert (out_dir / "wf.png").stat().st_size > 1000


def test_lorenz_curve_smoke(out_dir):
    from bot003.viz.policy_charts import generate_lorenz_curve

    out = generate_lorenz_curve(
        [1, 2, 3, 4, 5, 6, 7, 8, 9, 10], output_path=str(out_dir / "lorenz.png")
    )
    assert "gini" in out
    assert (out_dir / "lorenz.png").stat().st_size > 1000


def test_china_map_smoke(out_dir):
    from bot003.viz.geo_map import generate_china_map

    generate_china_map({"北京": 100, "上海": 80, "广东": 60}, output_path=str(out_dir / "cn.png"))
    assert (out_dir / "cn.png").stat().st_size > 1000


def test_world_map_smoke(out_dir):
    from bot003.viz.geo_map import generate_world_map

    generate_world_map({"US": 100, "CN": 80, "DE": 60}, output_path=str(out_dir / "w.png"))
    assert (out_dir / "w.png").stat().st_size > 1000


def test_dashboard_smoke(out_dir, tmp_path):
    from bot003.viz.dashboard import generate_dashboard

    csv = tmp_path / "d.csv"
    pd.DataFrame({"x": [1, 2, 3], "y": [4, 5, 6]}).to_csv(csv, index=False)
    generate_dashboard(
        data_path=str(csv),
        layout=[{"type": "line", "x": "x", "y": "y"}],
        output_path=str(out_dir / "dash.html"),
    )
    assert (out_dir / "dash.html").stat().st_size > 1000
