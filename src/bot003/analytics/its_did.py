"""ITS (Interrupted Time Series) and DID (Difference-in-Differences) computations.

Both estimators are implemented as ordinary least squares via
:func:`numpy.linalg.lstsq` — no scipy dependency.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_its(
    df: pd.DataFrame,
    time_col: str,
    outcome_col: str,
    intervention_index: int,
) -> dict:
    """Segmented regression for Interrupted Time Series analysis.

    Fits ``outcome = b0 + b1 * time + b2 * post + b3 * time_after_intervention``
    where ``post`` is 1 from ``intervention_index`` onwards, and
    ``time_after_intervention`` counts periods elapsed since the intervention
    (0 before intervention).

    Returns a dict with:
      - ``intercept``: b0
      - ``pre_slope``: b1 (slope before intervention)
      - ``level_change``: b2 (immediate level shift at intervention)
      - ``slope_change``: b3 (change in slope after intervention)
      - ``post_slope``: b1 + b3 (slope after intervention)
    """
    t = df[time_col].astype(float).values
    y = df[outcome_col].astype(float).values
    n = len(t)
    post = (np.arange(n) >= intervention_index).astype(float)
    time_after = np.maximum(0.0, np.arange(n) - intervention_index).astype(float)
    X = np.column_stack([np.ones(n), t, post, time_after])
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return {
        "intercept": float(coef[0]),
        "pre_slope": float(coef[1]),
        "level_change": float(coef[2]),
        "slope_change": float(coef[3]),
        "post_slope": float(coef[1] + coef[3]),
    }


def compute_did(
    df: pd.DataFrame,
    treatment_col: str,
    post_col: str,
    outcome_col: str,
) -> dict:
    """Two-way fixed effects Difference-in-Differences via OLS.

    Fits ``outcome = b0 + b1 * treatment + b2 * post + b3 * (treatment * post)``.

    Returns a dict with:
      - ``intercept``: b0 (control group, pre-period baseline)
      - ``treatment_effect``: b1 (pre-period treatment vs control gap)
      - ``time_effect``: b2 (control group pre-vs-post change)
      - ``did_effect``: b3 (the causal DID estimate)
    """
    t = df[treatment_col].astype(float).values
    p = df[post_col].astype(float).values
    y = df[outcome_col].astype(float).values
    interaction = t * p
    X = np.column_stack([np.ones_like(t), t, p, interaction])
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return {
        "intercept": float(coef[0]),
        "treatment_effect": float(coef[1]),
        "time_effect": float(coef[2]),
        "did_effect": float(coef[3]),
    }
