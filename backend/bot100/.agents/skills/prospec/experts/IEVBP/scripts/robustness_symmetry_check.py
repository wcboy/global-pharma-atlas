"""Robustness Symmetry Check — IEVBP v4.2 P4.

Scans OLS vs HAC regression results to identify coefficients whose statistical
significance flips between the two specifications. Produces hac_flip_summary.json
that the S7 hac_disclosure_gate will use to FAIL reports with asymmetric
disclosure.

Why this exists:
  v4.1 final_report §4.1 celebrated the favorable HAC flip (瑞舒原研 DDDs:
  OLS p=0.111 → HAC p=0.027, gained significance) but failed to disclose
  the unfavorable flip (瑞舒合并 DDDs: OLS p=0.024 → HAC p=0.140, lost
  significance). S7 now blocks reports that disclose gain but hide loss.

Usage:
    python3 scripts/robustness_symmetry_check.py <project_dir> [--output path.json]
    python3 scripts/robustness_symmetry_check.py selftest

Input files (under <project_dir>/data/):
    regression_results.csv       — OLS results (must contain p values)
    regression_results_hac.csv   — HAC Newey-West results
"""

from __future__ import annotations

import csv
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional


DEFAULT_ALPHA = 0.05


@dataclass
class Flip:
    category: str         # newly_significant | lost_significance
    series_id: str        # e.g., "瑞舒·合并·DDDs"
    coefficient: str      # e.g., "beta_2" or "β₂_pilot"
    ols_p: float
    hac_p: float
    ols_coef: Optional[float] = None
    hac_coef: Optional[float] = None
    note: str = ""

    def as_dict(self) -> dict:
        return {
            "category": self.category,
            "series_id": self.series_id,
            "coefficient": self.coefficient,
            "ols_p": self.ols_p,
            "hac_p": self.hac_p,
            "ols_coef": self.ols_coef,
            "hac_coef": self.hac_coef,
            "note": self.note,
        }


@dataclass
class FlipReport:
    alpha: float = DEFAULT_ALPHA
    newly_significant: List[Flip] = field(default_factory=list)
    lost_significance: List[Flip] = field(default_factory=list)

    @property
    def disclosure_mandatory(self) -> bool:
        """True if the report MUST discuss these flips — the trigger for S7 gate."""
        return len(self.lost_significance) > 0

    def as_dict(self) -> dict:
        return {
            "alpha": self.alpha,
            "n_newly_significant": len(self.newly_significant),
            "n_lost_significance": len(self.lost_significance),
            "disclosure_mandatory": self.disclosure_mandatory,
            "newly_significant": [f.as_dict() for f in self.newly_significant],
            "lost_significance": [f.as_dict() for f in self.lost_significance],
        }


# ---------------------------------------------------------------- core logic


def classify_flip(
    ols_p: float, hac_p: float, alpha: float = DEFAULT_ALPHA
) -> Optional[str]:
    """Return 'newly_significant', 'lost_significance', or None.

    >>> classify_flip(0.111, 0.027)
    'newly_significant'
    >>> classify_flip(0.024, 0.140)
    'lost_significance'
    >>> classify_flip(0.01, 0.02)  # both significant
    >>> classify_flip(0.3, 0.4)    # both non-significant
    >>> classify_flip(0.05, 0.05, alpha=0.05)  # edge case — neither strictly below
    """
    ols_sig = ols_p < alpha
    hac_sig = hac_p < alpha
    if (not ols_sig) and hac_sig:
        return "newly_significant"
    if ols_sig and (not hac_sig):
        return "lost_significance"
    return None


def compare(
    ols_rows: Iterable[dict],
    hac_rows: Iterable[dict],
    alpha: float = DEFAULT_ALPHA,
    key_cols: Optional[List[str]] = None,
) -> FlipReport:
    """Join OLS vs HAC rows on (key_cols) and emit a FlipReport.

    key_cols default: ('series_id', 'coefficient').

    Rows must contain columns: p (p-value), coef (optional for reference).

    >>> ols = [
    ...     {"series_id": "A", "coefficient": "β₂", "p": 0.111, "coef": 10.0},
    ...     {"series_id": "B", "coefficient": "β₂", "p": 0.024, "coef": 20.0},
    ...     {"series_id": "C", "coefficient": "β₂", "p": 0.001, "coef": 30.0},
    ... ]
    >>> hac = [
    ...     {"series_id": "A", "coefficient": "β₂", "p": 0.027, "coef": 10.1},
    ...     {"series_id": "B", "coefficient": "β₂", "p": 0.140, "coef": 20.1},
    ...     {"series_id": "C", "coefficient": "β₂", "p": 0.002, "coef": 30.1},
    ... ]
    >>> rpt = compare(ols, hac)
    >>> len(rpt.newly_significant), len(rpt.lost_significance)
    (1, 1)
    >>> rpt.newly_significant[0].series_id
    'A'
    >>> rpt.lost_significance[0].series_id
    'B'
    >>> rpt.disclosure_mandatory
    True
    """
    if key_cols is None:
        key_cols = ["series_id", "coefficient"]

    def key(row: dict) -> tuple:
        return tuple(row.get(c, "") for c in key_cols)

    hac_by_key = {key(r): r for r in hac_rows}
    report = FlipReport(alpha=alpha)

    for orow in ols_rows:
        k = key(orow)
        hrow = hac_by_key.get(k)
        if hrow is None:
            continue
        try:
            ols_p = float(orow["p"])
            hac_p = float(hrow["p"])
        except (KeyError, ValueError, TypeError):
            continue
        cat = classify_flip(ols_p, hac_p, alpha=alpha)
        if cat is None:
            continue
        flip = Flip(
            category=cat,
            series_id=orow.get("series_id", ""),
            coefficient=orow.get("coefficient", ""),
            ols_p=ols_p,
            hac_p=hac_p,
            ols_coef=_safe_float(orow.get("coef")),
            hac_coef=_safe_float(hrow.get("coef")),
        )
        if cat == "newly_significant":
            report.newly_significant.append(flip)
        else:
            report.lost_significance.append(flip)

    return report


def _safe_float(v) -> Optional[float]:
    """
    >>> _safe_float("3.14")
    3.14
    >>> _safe_float(None) is None
    True
    >>> _safe_float("n/a") is None
    True
    """
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- disclosure audit


def check_report_discloses(
    report_text: str, flip_report: FlipReport, keywords: Optional[List[str]] = None
) -> Dict[str, List[str]]:
    """For each lost_significance flip, check if the report mentions it nearby.

    The rule (conservative): the report must contain at least one disclosure
    keyword somewhere (global presence) AND mention the series_id somewhere.
    A stricter ±N-line proximity check is left for the S7 evaluator using file
    positions; this function is a lightweight pre-filter.

    >>> rpt = FlipReport()
    >>> rpt.lost_significance.append(
    ...     Flip(category="lost_significance", series_id="瑞舒·合并·DDDs",
    ...          coefficient="β₂", ols_p=0.024, hac_p=0.140)
    ... )
    >>> text = "我们在 §4.1 讨论了 瑞舒·合并·DDDs 在 HAC 下失显的情况。"
    >>> out = check_report_discloses(text, rpt)
    >>> out["missing"]
    []
    >>> out["ok"]
    ['瑞舒·合并·DDDs']

    >>> text2 = "我们只讨论了 瑞舒原研 DDDs 获得显著性。"  # omits 合并, no keyword
    >>> out2 = check_report_discloses(text2, rpt)
    >>> out2["missing"]
    ['瑞舒·合并·DDDs']
    """
    if keywords is None:
        keywords = [
            "HAC下失显",
            "HAC 下失显",
            "失去显著性",
            "稳健性削弱",
            "lost significance",
            "异方差稳健性让显著性消失",
        ]

    has_any_keyword = any(kw in report_text for kw in keywords)

    ok: List[str] = []
    missing: List[str] = []
    for flip in flip_report.lost_significance:
        # Require both (a) the specific series mentioned, (b) at least one keyword
        # somewhere in the report.
        series_mentioned = flip.series_id in report_text
        if series_mentioned and has_any_keyword:
            ok.append(flip.series_id)
        else:
            missing.append(flip.series_id)

    return {"ok": ok, "missing": missing}


# ---------------------------------------------------------------- CLI helpers


def _read_csv(path: Path) -> List[dict]:
    with open(path, "r", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        return list(reader)


def _cli(argv: List[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0

    project_dir = Path(argv[0])
    data_dir = project_dir / "data"
    ols_path = data_dir / "regression_results.csv"
    hac_path = data_dir / "regression_results_hac.csv"

    if not ols_path.exists() or not hac_path.exists():
        print(
            f"[P4] missing regression_results{{,_hac}}.csv under {data_dir}",
            file=sys.stderr,
        )
        return 2

    ols_rows = _read_csv(ols_path)
    hac_rows = _read_csv(hac_path)

    # Detect column naming — try a few common aliases before giving up.
    key_cols = _detect_key_cols(ols_rows)
    report = compare(ols_rows, hac_rows, key_cols=key_cols)

    out_dict = report.as_dict()
    output_idx = next((i for i, a in enumerate(argv) if a == "--output"), None)
    if output_idx is not None and output_idx + 1 < len(argv):
        target = Path(argv[output_idx + 1])
    else:
        target = data_dir / "hac_flip_summary.json"
    target.write_text(json.dumps(out_dict, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[P4] wrote {target}  (disclosure_mandatory={report.disclosure_mandatory})")
    return 0


def _detect_key_cols(rows: List[dict]) -> List[str]:
    """Return best-guess join keys based on the first row's headers.

    >>> _detect_key_cols([{"series_id": "A", "coefficient": "β₂"}])
    ['series_id', 'coefficient']
    >>> _detect_key_cols([{"model": "A", "term": "β₂"}])
    ['model', 'term']
    >>> _detect_key_cols([{"series": "A", "param": "β₂"}])
    ['series', 'param']
    """
    if not rows:
        return ["series_id", "coefficient"]
    headers = rows[0].keys()
    candidates = [
        ("series_id", "coefficient"),
        ("model", "term"),
        ("series", "param"),
        ("series", "coefficient"),
        ("model_id", "coef_name"),
    ]
    for a, b in candidates:
        if a in headers and b in headers:
            return [a, b]
    return ["series_id", "coefficient"]


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "selftest":
        import doctest
        failures, tests = doctest.testmod(verbose=False)
        print(f"robustness_symmetry_check.py — {tests - failures}/{tests} doctests passed")
        sys.exit(1 if failures else 0)
    sys.exit(_cli(args))
