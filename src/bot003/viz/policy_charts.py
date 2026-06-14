"""Policy analysis chart generators (8 functions).

Migrated from ``skills_original/policy_chart_skill.py``. The ``TOOLS``
schema block and ``execute()`` dispatcher have been stripped — those
belong in ``bot003.mcp.tools`` (C6).

Signatures were normalised to take already-parsed kwargs + an explicit
``output_path`` (the MCP layer resolves paths and loads data). Each
function returns a dict with at least ``{"path": str}``, plus any
computation-specific extras (e.g. ``gini``, ITS regression coefficients).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from bot003.viz._theme import PALETTE, PLOTLY_TEMPLATE, apply_mpl_theme

# ── helpers ──────────────────────────────────────────────────────────


def _save_mpl(fig, output_path: str) -> None:
    fig.savefig(output_path, bbox_inches="tight")
    import matplotlib.pyplot as plt

    plt.close(fig)


def _save_plotly(fig, output_path: str, *, fmt: str | None = None) -> None:
    """Save a Plotly figure as HTML or PNG based on ``fmt``/path suffix.

    If ``fmt`` is ``None``, infer from ``output_path``. PNG output requires
    ``kaleido`` (installed as a runtime dep); if it's missing at call time
    we raise a clear RuntimeError.
    """
    if fmt is None:
        fmt = "png" if output_path.lower().endswith(".png") else "html"
    if fmt == "html":
        fig.write_html(output_path, include_plotlyjs="cdn")
    elif fmt == "png":
        try:
            fig.write_image(output_path, width=1200, height=800, scale=2)
        except Exception as exc:  # pragma: no cover - depends on kaleido
            raise RuntimeError(
                f"Failed to write PNG via kaleido: {exc}. Ensure kaleido is installed."
            ) from exc
    else:
        raise ValueError(f"Unsupported format: {fmt!r}")


# ── 1. ITS chart ─────────────────────────────────────────────────────


def generate_its_chart(
    df: pd.DataFrame,
    time_col: str,
    outcome_col: str,
    intervention_index: int,
    output_path: str,
) -> dict:
    """Interrupted Time Series chart with segmented regression overlay."""
    import matplotlib.pyplot as plt

    from bot003.analytics.its_did import compute_its

    apply_mpl_theme()
    res = compute_its(df, time_col, outcome_col, intervention_index)
    fig, ax = plt.subplots()
    ax.plot(df[time_col], df[outcome_col], "o-", color=PALETTE[0], label="observed")
    ax.axvline(
        df[time_col].iloc[intervention_index], color=PALETTE[1], ls="--", label="intervention"
    )
    ax.set_title(f"ITS: level Δ={res['level_change']:.2f}, slope Δ={res['slope_change']:.4f}")
    ax.set_xlabel(time_col)
    ax.set_ylabel(outcome_col)
    ax.legend()
    _save_mpl(fig, output_path)
    return {"path": output_path, **res}


# ── 2. DID chart ─────────────────────────────────────────────────────


def generate_did_chart(
    df: pd.DataFrame,
    treatment_col: str,
    post_col: str,
    outcome_col: str,
    output_path: str,
) -> dict:
    """Difference-in-Differences 2x2 mean plot with compute_did result."""
    import matplotlib.pyplot as plt

    from bot003.analytics.its_did import compute_did

    apply_mpl_theme()
    res = compute_did(df, treatment_col, post_col, outcome_col)

    # Compute group means over the 2x2 grid for plotting.
    agg = df.groupby([treatment_col, post_col])[outcome_col].mean().reset_index()
    fig, ax = plt.subplots()
    for i, treat in enumerate(sorted(agg[treatment_col].unique())):
        sub = agg[agg[treatment_col] == treat].sort_values(post_col)
        label = f"treatment={treat}"
        ax.plot(sub[post_col], sub[outcome_col], "o-", color=PALETTE[i % len(PALETTE)], label=label)
    ax.set_title(f"DID: did_effect={res['did_effect']:.3f}")
    ax.set_xlabel(post_col)
    ax.set_ylabel(outcome_col)
    ax.legend()
    _save_mpl(fig, output_path)
    return {"path": output_path, **res}


# ── 3. Forest plot ───────────────────────────────────────────────────


def generate_forest_plot(
    studies: Sequence[dict],
    output_path: str,
) -> dict:
    """Forest plot of effect sizes with 95% confidence intervals.

    Each study dict must have ``name``, ``effect``, ``ci_low``, ``ci_high``.
    """
    import matplotlib.pyplot as plt

    apply_mpl_theme()
    names = [s["name"] for s in studies]
    effects = np.array([s["effect"] for s in studies], dtype=float)
    lows = np.array([s["ci_low"] for s in studies], dtype=float)
    highs = np.array([s["ci_high"] for s in studies], dtype=float)
    err_low = effects - lows
    err_high = highs - effects

    y = np.arange(len(studies))
    fig, ax = plt.subplots(figsize=(8, max(4, 0.5 * len(studies) + 2)))
    ax.errorbar(
        effects, y, xerr=[err_low, err_high], fmt="s", color="navy", ecolor="navy", capsize=3
    )
    # Null line at 0 (mean difference convention).
    ax.axvline(0, ls="--", color="black", lw=1)
    ax.set_yticks(y)
    ax.set_yticklabels(names)
    ax.invert_yaxis()
    ax.set_xlabel("Effect size (95% CI)")
    ax.set_title("Forest plot")
    _save_mpl(fig, output_path)
    return {"path": output_path}


# ── 4. Sankey (Plotly; HTML or PNG via kaleido) ──────────────────────


def generate_sankey(
    nodes: Sequence[str],
    links: Sequence[dict],
    output_path: str,
    format: str = "html",
) -> dict:
    """Sankey diagram. ``format`` is ``"html"`` (default) or ``"png"``.

    ``nodes`` is a list of labels; ``links`` is a list of
    ``{"source": int, "target": int, "value": float}`` dicts indexing
    into ``nodes``.
    """
    import plotly.graph_objects as go

    src = [lk["source"] for lk in links]
    tgt = [lk["target"] for lk in links]
    val = [lk["value"] for lk in links]
    fig = go.Figure(
        data=[
            go.Sankey(
                node={
                    "pad": 15,
                    "thickness": 20,
                    "line": {"color": "black", "width": 0.5},
                    "label": list(nodes),
                },
                link={"source": src, "target": tgt, "value": val},
            )
        ]
    )
    fig.update_layout(template=PLOTLY_TEMPLATE, title="Sankey", font_size=10)
    _save_plotly(fig, output_path, fmt=format)
    return {"path": output_path, "format": format}


# ── 5. Radar chart ───────────────────────────────────────────────────


def generate_radar_chart(
    categories: Sequence[str],
    series: Sequence[dict],
    output_path: str,
) -> dict:
    """Radar / spider chart.

    ``series`` is a list of ``{"name": str, "values": [float, ...]}``
    where each ``values`` list aligns with ``categories``.
    """
    import matplotlib.pyplot as plt

    apply_mpl_theme()
    n = len(categories)
    angles = np.linspace(0, 2 * np.pi, n, endpoint=False).tolist()
    # Close the polygon by repeating the first angle.
    angles_closed = angles + [angles[0]]

    fig, ax = plt.subplots(subplot_kw={"polar": True}, figsize=(7, 7))
    for i, s in enumerate(series):
        vals = list(s["values"]) + [s["values"][0]]
        color = PALETTE[i % len(PALETTE)]
        ax.plot(angles_closed, vals, "-", color=color, label=s.get("name", f"S{i}"))
        ax.fill(angles_closed, vals, color=color, alpha=0.2)
    ax.set_xticks(angles)
    ax.set_xticklabels(list(categories))
    ax.set_title("Radar chart")
    ax.legend(loc="upper right", bbox_to_anchor=(1.25, 1.1))
    _save_mpl(fig, output_path)
    return {"path": output_path}


# ── 6. Funnel chart ──────────────────────────────────────────────────


def generate_funnel_chart(
    stages: Sequence[dict],
    output_path: str,
) -> dict:
    """Funnel chart. ``stages`` is a list of ``{"label": str, "value": number}``."""
    import matplotlib.pyplot as plt

    apply_mpl_theme()
    labels = [s["label"] for s in stages]
    values = [float(s["value"]) for s in stages]
    y = np.arange(len(stages))
    fig, ax = plt.subplots(figsize=(8, max(3, 0.7 * len(stages) + 2)))
    ax.barh(y, values, color=PALETTE[0], edgecolor="white")
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlabel("Value")
    ax.set_title("Funnel chart")
    for i, v in enumerate(values):
        ax.text(v, i, f" {v:g}", va="center")
    _save_mpl(fig, output_path)
    return {"path": output_path}


# ── 7. Waterfall chart ───────────────────────────────────────────────


def generate_waterfall(
    categories: Sequence[str],
    values: Sequence[float],
    output_path: str,
) -> dict:
    """Waterfall chart: running-total bar chart of positive/negative deltas."""
    import matplotlib.pyplot as plt

    apply_mpl_theme()
    vals = np.array(values, dtype=float)
    # Cumulative offset so each bar starts where the previous one ended.
    cum = np.concatenate([[0.0], np.cumsum(vals)])[:-1]
    colors = [PALETTE[2] if v >= 0 else PALETTE[1] for v in vals]
    fig, ax = plt.subplots()
    x = np.arange(len(categories))
    ax.bar(x, vals, bottom=cum, color=colors, edgecolor="black")
    # Connector lines between bars.
    for i in range(len(vals) - 1):
        ax.plot([i + 0.4, i + 1 - 0.4], [cum[i] + vals[i], cum[i] + vals[i]], color="grey", lw=1)
    ax.set_xticks(x)
    ax.set_xticklabels(list(categories))
    ax.axhline(0, color="black", lw=0.5)
    ax.set_title("Waterfall chart")
    _save_mpl(fig, output_path)
    return {"path": output_path}


# ── 8. Lorenz curve + Gini ───────────────────────────────────────────


def generate_lorenz_curve(
    values: Sequence[float],
    output_path: str,
    label: str | None = None,
) -> dict:
    """Lorenz curve with computed Gini coefficient.

    Filters out non-positive values before computing the cumulative
    distribution (Lorenz is only defined on non-negative support).
    """
    import matplotlib.pyplot as plt

    apply_mpl_theme()
    arr = np.sort(np.asarray(values, dtype=float))
    arr = arr[arr > 0]
    if len(arr) == 0:
        raise ValueError("No positive values — cannot compute Lorenz curve.")
    n = len(arr)
    cum = np.cumsum(arr)
    lorenz = np.concatenate([[0.0], cum / cum[-1]])
    p = np.concatenate([[0.0], np.arange(1, n + 1) / n])
    # Gini via trapezoidal AUC under Lorenz curve: Gini = 1 - 2 * AUC.
    auc = float(np.trapezoid(lorenz, p))
    gini = 1.0 - 2.0 * auc

    fig, ax = plt.subplots()
    ax.plot(p, lorenz, "-", color=PALETTE[0], label=label or "Lorenz curve")
    ax.fill_between(p, lorenz, alpha=0.2, color=PALETTE[0])
    ax.plot([0, 1], [0, 1], "--", color="black", label="equality")
    ax.set_xlabel("Cumulative population share")
    ax.set_ylabel("Cumulative value share")
    ax.set_title(f"Lorenz curve — Gini = {gini:.4f}")
    ax.legend()
    _save_mpl(fig, output_path)
    return {"path": output_path, "gini": gini}
