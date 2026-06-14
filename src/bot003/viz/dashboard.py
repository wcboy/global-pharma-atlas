"""HTML dashboard builder.

Generates a single HTML file containing one or more Plotly figures
described by a simple ``layout`` spec. This replaces the archived
``web_drawing_skill.generate_dashboard`` which consumed pre-rendered
HTML snippets; here we accept a data path + a list of chart specs
and do the plotting.

Supported ``layout`` item types: ``line``, ``bar``, ``scatter``, ``pie``.
Each item takes ``x`` / ``y`` column names (or ``names`` / ``values`` for
pie). Unknown types fall back to ``line``.
"""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from bot003.viz._theme import PLOTLY_TEMPLATE

_HTML_SHELL = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>{title}</title>
<style>
body {{ font-family: sans-serif; margin: 0; padding: 20px;
        background: #f9fafb; color: #111827; }}
h1 {{ margin: 0 0 20px; font-size: 22px; }}
.grid {{ display: grid; gap: 20px;
          grid-template-columns: repeat(auto-fit, minmax(480px, 1fr)); }}
.card {{ background: white; padding: 16px; border-radius: 8px;
         box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
</style>
</head>
<body>
<h1>{title}</h1>
<div class="grid">
{cards}
</div>
</body>
</html>
"""


def _load(data_path: str) -> pd.DataFrame:
    p = str(data_path)
    if p.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(p)
    return pd.read_csv(p)


def _make_figure(df: pd.DataFrame, spec: dict):
    import plotly.express as px

    kind = str(spec.get("type", "line")).lower()
    title = spec.get("title", "")
    if kind == "bar":
        fig = px.bar(df, x=spec["x"], y=spec["y"], title=title)
    elif kind == "scatter":
        fig = px.scatter(df, x=spec["x"], y=spec["y"], color=spec.get("color"), title=title)
    elif kind == "pie":
        fig = px.pie(df, names=spec["names"], values=spec["values"], title=title)
    else:  # line (default / fallback)
        fig = px.line(df, x=spec["x"], y=spec["y"], title=title, markers=True)
    fig.update_layout(template=PLOTLY_TEMPLATE, margin={"l": 40, "r": 20, "t": 40, "b": 40})
    return fig


def generate_dashboard(
    data_path: str,
    layout: Sequence[dict],
    output_path: str,
    title: str | None = None,
) -> dict:
    """Build an HTML dashboard from a CSV/Excel + layout spec.

    Returns ``{"path": str, "chart_count": int}``.
    """
    df = _load(data_path)
    cards_html: list[str] = []
    include_js = "cdn"  # load Plotly once from CDN in the first chart div
    for _i, spec in enumerate(layout):
        fig = _make_figure(df, spec)
        # First fragment loads Plotly from CDN; subsequent ones don't.
        fragment = fig.to_html(full_html=False, include_plotlyjs=include_js)
        include_js = False
        cards_html.append(f'<div class="card">{fragment}</div>')

    html = _HTML_SHELL.format(
        title=title or "Dashboard",
        cards="\n".join(cards_html),
    )
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    return {"path": output_path, "chart_count": len(layout)}
