"""Shared chart styling constants."""

from __future__ import annotations

import matplotlib as mpl

MPL_STYLE = {
    "figure.figsize": (10, 6),
    "figure.dpi": 100,
    "axes.titlesize": 14,
    "axes.labelsize": 12,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "font.family": "sans-serif",
}

PLOTLY_TEMPLATE = "plotly_white"

PALETTE = ["#2563eb", "#dc2626", "#16a34a", "#ca8a04", "#7c3aed", "#0891b2"]


def apply_mpl_theme() -> None:
    mpl.rcParams.update(MPL_STYLE)
