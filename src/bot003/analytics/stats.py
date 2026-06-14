"""Lightweight stat utilities (analyze_csv, pivot_table, statistical_test)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
from scipy import stats as _scipy

from bot003.config import SETTINGS

SAFE_NAME = re.compile(r"^[a-zA-Z0-9_\-./]+$")


def _safe_output_path(name: str, suffix: str) -> Path:
    """Resolve ``<output_dir>/pivots/<name><suffix>`` guarding against traversal."""
    if not SAFE_NAME.match(name):
        raise ValueError(f"Unsafe filename: {name}")
    SETTINGS.output_dir.mkdir(parents=True, exist_ok=True)
    pivots_dir = SETTINGS.output_dir / "pivots"
    pivots_dir.mkdir(exist_ok=True)
    out = (pivots_dir / f"{name}{suffix}").resolve()
    if not str(out).startswith(str(SETTINGS.output_dir.resolve())):
        raise ValueError("Path traversal detected")
    return out


def analyze_csv(path: str, head_rows: int = 5) -> dict[str, Any]:
    """Return shape, dtypes, missing counts, and a head sample of a CSV."""
    df = pd.read_csv(path)
    return {
        "shape": list(df.shape),
        "dtypes": {c: str(df[c].dtype) for c in df.columns},
        "missing": {c: int(df[c].isna().sum()) for c in df.columns},
        "sample": json.loads(df.head(head_rows).to_json(orient="records")),
    }


def pivot_table(
    path: str,
    index: str,
    values: str,
    columns: str | None = None,
    aggfunc: str = "mean",
) -> dict[str, Any]:
    """Pivot a CSV, write result under the output dir, return path + preview."""
    df = pd.read_csv(path)
    pivot = pd.pivot_table(df, index=index, columns=columns, values=values, aggfunc=aggfunc)
    out = _safe_output_path(f"pivot_{Path(path).stem}", ".csv")
    pivot.to_csv(out)
    return {"path": str(out), "preview": json.loads(pivot.head().to_json())}


def statistical_test(path: str, test_type: str, cols: list[str]) -> dict[str, Any]:
    """Run one of t-test / pearson-corr / chi2 on columns of a CSV."""
    df = pd.read_csv(path)
    if test_type == "t-test":
        a, b = df[cols[0]].dropna(), df[cols[1]].dropna()
        s, p = _scipy.ttest_ind(a, b)
        return {
            "statistic": float(s),
            "pvalue": float(p),
            "interpretation": "Reject H0" if p < 0.05 else "Fail to reject H0",
        }
    if test_type == "corr":
        s, p = _scipy.pearsonr(df[cols[0]].dropna(), df[cols[1]].dropna())
        return {
            "statistic": float(s),
            "pvalue": float(p),
            "interpretation": f"r={s:.3f}",
        }
    if test_type == "chi2":
        ct = pd.crosstab(df[cols[0]], df[cols[1]])
        s, p, dof, _ = _scipy.chi2_contingency(ct)
        return {
            "statistic": float(s),
            "pvalue": float(p),
            "dof": int(dof),
            "interpretation": "Dependent" if p < 0.05 else "Independent",
        }
    raise ValueError(f"Unknown test_type: {test_type}")
