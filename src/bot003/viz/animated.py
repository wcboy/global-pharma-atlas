"""Animated charts: generic time-slider chart + bar-chart race.

Outputs animated GIFs using matplotlib's ``FuncAnimation`` +
``PillowWriter``. The archived Plotly implementation produced HTML
with a slider; we render GIFs here so MCP clients can embed/download
the animation directly without a JS runtime.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from bot003.viz._theme import PALETTE, apply_mpl_theme


def _load(data_path: str) -> pd.DataFrame:
    p = str(data_path)
    if p.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(p)
    return pd.read_csv(p)


def generate_animated_chart(
    data_path: str,
    time_col: str,
    value_col: str,
    output_path: str,
    series_col: str | None = None,
) -> dict:
    """Animated line chart: frame per unique ``time_col`` value.

    Progressively reveals the time series (frame ``k`` shows the first
    ``k+1`` points). If ``series_col`` is given, draws one line per series.
    """
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation, PillowWriter

    apply_mpl_theme()
    df = _load(data_path).copy()
    # Maintain chronological order; frames are drawn in the order seen.
    times = list(dict.fromkeys(df[time_col].tolist()))
    n_frames = len(times)
    if n_frames == 0:
        raise ValueError("No rows to animate.")

    fig, ax = plt.subplots()
    if series_col is None:
        (line,) = ax.plot([], [], "o-", color=PALETTE[0])
    else:
        series_names = list(df[series_col].unique())
        lines = {
            name: ax.plot([], [], "o-", color=PALETTE[i % len(PALETTE)], label=name)[0]
            for i, name in enumerate(series_names)
        }
        ax.legend()

    # Axis limits from the full dataset so frames don't jitter.
    x_vals = pd.to_numeric(df[time_col], errors="coerce")
    y_vals = pd.to_numeric(df[value_col], errors="coerce")
    ax.set_xlim(float(x_vals.min()), float(x_vals.max()))
    ypad = (float(y_vals.max()) - float(y_vals.min())) * 0.1 or 1.0
    ax.set_ylim(float(y_vals.min()) - ypad, float(y_vals.max()) + ypad)
    ax.set_xlabel(time_col)
    ax.set_ylabel(value_col)

    def update(frame_idx: int):
        sub = df[df[time_col].isin(times[: frame_idx + 1])]
        if series_col is None:
            line.set_data(sub[time_col], sub[value_col])
            return (line,)
        artists = []
        for name, ln in lines.items():
            part = sub[sub[series_col] == name]
            ln.set_data(part[time_col], part[value_col])
            artists.append(ln)
        return tuple(artists)

    ax.set_title(f"Animated: {value_col} over {time_col}")
    anim = FuncAnimation(fig, update, frames=n_frames, blit=False, interval=300)
    writer = PillowWriter(fps=4)
    anim.save(output_path, writer=writer)
    plt.close(fig)
    return {"path": output_path, "frames": n_frames}


def generate_bar_race(
    data_path: str,
    time_col: str,
    entity_col: str,
    value_col: str,
    output_path: str,
    top_n: int = 10,
) -> dict:
    """Bar-chart race: one frame per ``time_col`` value.

    Each frame shows the top ``top_n`` entities by ``value_col``, sorted
    descending. Colors are stable across frames (one per entity).
    """
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation, PillowWriter

    apply_mpl_theme()
    df = _load(data_path).copy()
    df = df.dropna(subset=[time_col, entity_col, value_col])
    times = list(dict.fromkeys(df[time_col].tolist()))
    if not times:
        raise ValueError("No rows to animate.")

    # Stable color per entity.
    entities = list(df[entity_col].unique())
    color_map = {e: PALETTE[i % len(PALETTE)] for i, e in enumerate(entities)}

    # Pre-compute sorted slice per frame.
    frames = []
    for t in times:
        sub = (
            df[df[time_col] == t]
            .groupby(entity_col, as_index=False)[value_col]
            .first()
            .sort_values(value_col, ascending=True)
            .tail(top_n)
        )
        frames.append((t, sub))

    x_max = float(df[value_col].max()) * 1.1 or 1.0
    fig, ax = plt.subplots(figsize=(10, max(4, 0.4 * top_n + 2)))

    def update(frame_idx: int):
        ax.clear()
        t, sub = frames[frame_idx]
        labels = sub[entity_col].astype(str).tolist()
        vals = sub[value_col].astype(float).tolist()
        colors = [color_map[e] for e in sub[entity_col]]
        y = np.arange(len(labels))
        ax.barh(y, vals, color=colors, edgecolor="white")
        ax.set_yticks(y)
        ax.set_yticklabels(labels)
        ax.set_xlim(0, x_max)
        ax.set_xlabel(value_col)
        ax.set_title(f"Bar race — {time_col}={t}")
        for i, v in enumerate(vals):
            ax.text(v, i, f" {v:g}", va="center")
        return []

    anim = FuncAnimation(fig, update, frames=len(frames), blit=False, interval=500)
    writer = PillowWriter(fps=2)
    anim.save(output_path, writer=writer)
    plt.close(fig)
    return {"path": output_path, "frames": len(frames)}
