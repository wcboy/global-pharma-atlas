"""E5 K6: Temporal Validity (v4.2 P3).

Detects mismatches between `policy_events.json` and the `intervention_points[]`
declared in harness. Flags staggered rollout / phased expansion / rolling
enrollment / dual intervention patterns (see `knowledge/policy_patterns.md`)
and fails the S5 post-review when single-point ITS is used over a multi-policy
timeline.

This is the v4.2 replacement for the v4.1 blind spot in which E5 verified
only that the source_class rule partitioned 262,887 rows 100% (set-covering
semantics) without checking whether the single t₀ was temporally valid.

Evidence anchor for this check:
    projects/statin-vbp-its-replication/data/appendix/golden_master_comparison.md §2.3
    瑞舒中选仿制 DDDs β₂: paper +347.87 vs v4.1 -145.29 (sign flip)
    Root cause: single t=15=2019-04 ignored expansion at 2019-09 (PTRN-002).

Run as module:  python3 -m scripts.e5_checks.check_k6_temporal_validity <project>
Run doctests:   python3 scripts/e5_checks/check_k6_temporal_validity.py
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_YM_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


def _ym_to_months(ym: str) -> int:
    """Convert YYYY-MM to absolute month index (year*12 + month).

    >>> _ym_to_months("2019-04")
    24232
    >>> _ym_to_months("2019-09") - _ym_to_months("2019-04")
    5
    """
    m = _YM_RE.match(ym)
    if not m:
        raise ValueError(f"Bad year_month: {ym!r}")
    return int(m.group(1)) * 12 + int(m.group(2))


@dataclass
class Finding:
    pattern_id: str
    severity: str        # CRITICAL | WARN | INFO
    summary: str
    evidence: Dict       # machine-readable details

    def as_dict(self) -> dict:
        return {
            "pattern_id": self.pattern_id,
            "severity": self.severity,
            "summary": self.summary,
            "evidence": self.evidence,
        }


@dataclass
class K6Report:
    verdict: str                    # PASS | PASS_WITH_WARNINGS | BLOCKED
    findings: List[Finding] = field(default_factory=list)
    declared_intervention_points: List[str] = field(default_factory=list)
    detected_effective_dates: List[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "verdict": self.verdict,
            "declared_intervention_points": self.declared_intervention_points,
            "detected_effective_dates": self.detected_effective_dates,
            "findings": [f.as_dict() for f in self.findings],
        }


# --------------------------------------------------------------- pattern rules


def detect_staggered_rollout(events: List[dict]) -> Optional[Finding]:
    """PTRN-001: Same policy_id spans ≥2 effective dates.

    >>> ev = [
    ...     {"effective_date": "2023-04", "policy_id": "省际联盟"},
    ...     {"effective_date": "2023-05", "policy_id": "省际联盟"},
    ... ]
    >>> detect_staggered_rollout(ev).pattern_id
    'PTRN-001'
    >>> detect_staggered_rollout([{"effective_date": "2023-04", "policy_id": "省际联盟"}]) is None
    True
    """
    by_policy: Dict[str, List[str]] = {}
    for ev in events:
        by_policy.setdefault(ev["policy_id"], []).append(ev["effective_date"])
    for pid, dates in by_policy.items():
        uniq = sorted(set(dates))
        if len(uniq) >= 2:
            return Finding(
                pattern_id="PTRN-001",
                severity="CRITICAL",
                summary=f"Staggered rollout detected: policy_id={pid!r} spans {len(uniq)} effective dates {uniq}",
                evidence={"policy_id": pid, "effective_dates": uniq},
            )
    return None


def detect_phased_expansion(events: List[dict]) -> Optional[Finding]:
    """PTRN-002: Multiple distinct policy_ids covering overlapping generics.

    This is the rosuvastatin 4+7/expansion pattern — the root cause of the
    β₂ sign flip in v4.1.

    >>> ev = [
    ...     {"effective_date": "2019-04", "policy_id": "NVBP_4plus7",
    ...      "eligible_firms": [{"generic_name": "阿托伐他汀", "firm": "A"}]},
    ...     {"effective_date": "2019-09", "policy_id": "NVBP_expansion",
    ...      "eligible_firms": [{"generic_name": "阿托伐他汀", "firm": "B"},
    ...                         {"generic_name": "瑞舒伐他汀", "firm": "C"}]},
    ... ]
    >>> detect_phased_expansion(ev).pattern_id
    'PTRN-002'
    >>> detect_phased_expansion([ev[0]]) is None
    True
    """
    by_policy_generics: Dict[str, set] = {}
    policy_dates: Dict[str, str] = {}
    for ev in events:
        pid = ev["policy_id"]
        by_policy_generics.setdefault(pid, set())
        policy_dates.setdefault(pid, ev["effective_date"])
        for f in ev.get("eligible_firms", []):
            by_policy_generics[pid].add(f["generic_name"])

    policies = list(by_policy_generics.keys())
    for i in range(len(policies)):
        for j in range(i + 1, len(policies)):
            p1, p2 = policies[i], policies[j]
            overlap = by_policy_generics[p1] & by_policy_generics[p2]
            if overlap:
                return Finding(
                    pattern_id="PTRN-002",
                    severity="CRITICAL",
                    summary=f"Phased expansion: policies {p1!r} and {p2!r} share generics {sorted(overlap)}",
                    evidence={
                        "policy_1": {"id": p1, "date": policy_dates[p1]},
                        "policy_2": {"id": p2, "date": policy_dates[p2]},
                        "overlapping_generics": sorted(overlap),
                    },
                )
    return None


def detect_rolling_enrollment(events: List[dict]) -> Optional[Finding]:
    """PTRN-003: Same policy_id spans ≥6 months of effective dates.

    >>> ev = [
    ...     {"effective_date": "2023-04", "policy_id": "国家集采"},
    ...     {"effective_date": "2023-12", "policy_id": "国家集采"},
    ... ]
    >>> detect_rolling_enrollment(ev).pattern_id
    'PTRN-003'
    >>> ev_narrow = [
    ...     {"effective_date": "2023-04", "policy_id": "国家集采"},
    ...     {"effective_date": "2023-06", "policy_id": "国家集采"},
    ... ]
    >>> detect_rolling_enrollment(ev_narrow) is None
    True
    """
    by_policy: Dict[str, List[str]] = {}
    for ev in events:
        by_policy.setdefault(ev["policy_id"], []).append(ev["effective_date"])
    for pid, dates in by_policy.items():
        months = [_ym_to_months(d) for d in dates]
        if months and (max(months) - min(months)) >= 6:
            return Finding(
                pattern_id="PTRN-003",
                severity="WARN",
                summary=f"Rolling enrollment: policy_id={pid!r} spans {max(months)-min(months)} months",
                evidence={"policy_id": pid, "span_months": max(months) - min(months)},
            )
    return None


def detect_dual_intervention(events: List[dict]) -> Optional[Finding]:
    """PTRN-004: Two distinct policies effective within 3 months of each other.

    >>> ev = [
    ...     {"effective_date": "2023-04", "policy_id": "集采"},
    ...     {"effective_date": "2023-05", "policy_id": "价格规范"},
    ... ]
    >>> detect_dual_intervention(ev).pattern_id
    'PTRN-004'
    >>> ev_far = [
    ...     {"effective_date": "2023-04", "policy_id": "集采"},
    ...     {"effective_date": "2023-12", "policy_id": "价格规范"},
    ... ]
    >>> detect_dual_intervention(ev_far) is None
    True
    """
    by_policy_dates: Dict[str, int] = {}
    for ev in events:
        pid = ev["policy_id"]
        months = _ym_to_months(ev["effective_date"])
        by_policy_dates[pid] = min(by_policy_dates.get(pid, months), months)

    policies = list(by_policy_dates.items())
    for i in range(len(policies)):
        for j in range(i + 1, len(policies)):
            p1, m1 = policies[i]
            p2, m2 = policies[j]
            if abs(m1 - m2) <= 3:
                return Finding(
                    pattern_id="PTRN-004",
                    severity="WARN",
                    summary=f"Dual intervention: {p1!r} and {p2!r} effective within {abs(m1-m2)} months",
                    evidence={"policy_1": p1, "policy_2": p2, "months_apart": abs(m1 - m2)},
                )
    return None


# --------------------------------------------------------------- main audit


def detect_coverage_gap(
    events: List[dict], intervention_points: List[str]
) -> Optional[Finding]:
    """PTRN-COV: Declared intervention_points do not cover all effective_dates.

    This is an independent safety net — even if no PTRN-001..004 matches,
    any effective_date in policy_events.json that is missing from
    intervention_points[] is a modeling gap.

    >>> ev = [{"effective_date": "2019-04", "policy_id": "P1"},
    ...       {"effective_date": "2019-09", "policy_id": "P2"}]
    >>> detect_coverage_gap(ev, ["2019-04"]).pattern_id
    'PTRN-COV'
    >>> detect_coverage_gap(ev, ["2019-04", "2019-09"]) is None
    True
    >>> detect_coverage_gap([], ["2019-04"]) is None
    True
    """
    if not events:
        return None
    effective = set(ev["effective_date"] for ev in events)
    declared = set(intervention_points or [])
    uncovered = sorted(effective - declared)
    if not uncovered:
        return None
    return Finding(
        pattern_id="PTRN-COV",
        severity="CRITICAL",
        summary=f"Declared intervention_points missing {len(uncovered)} effective_date(s): {uncovered}",
        evidence={"uncovered": uncovered, "declared": sorted(declared)},
    )


def audit(
    policy_events: dict,
    intervention_points: List[str],
    single_intervention_justification: Optional[str] = None,
) -> K6Report:
    """Run the full K6 audit.

    >>> # Case 1 — statin-like phased expansion (overlapping generics),
    >>> # single intervention → BLOCKED by PTRN-002
    >>> pe = {
    ...     "events": [
    ...         {"effective_date": "2019-04", "policy_id": "NVBP_4plus7",
    ...          "eligible_firms": [{"generic_name": "阿托伐他汀钙片", "firm": "嘉林"}]},
    ...         {"effective_date": "2019-09", "policy_id": "NVBP_expansion",
    ...          "eligible_firms": [{"generic_name": "阿托伐他汀钙片", "firm": "齐鲁"},
    ...                             {"generic_name": "瑞舒伐他汀钙片", "firm": "正大天晴"}]},
    ...     ]
    ... }
    >>> rpt = audit(pe, intervention_points=["2019-04"])
    >>> rpt.verdict
    'BLOCKED'
    >>> any(f.pattern_id == "PTRN-002" for f in rpt.findings)
    True

    >>> # Case 2 — same pattern but multi-intervention correctly declared → PASS
    >>> rpt = audit(pe, intervention_points=["2019-04", "2019-09"])
    >>> rpt.verdict
    'PASS'

    >>> # Case 3 — single-policy single-event single-intervention → PASS
    >>> pe_simple = {
    ...     "events": [
    ...         {"effective_date": "2019-04", "policy_id": "NVBP_4plus7",
    ...          "eligible_firms": [{"generic_name": "阿托伐他汀钙片", "firm": "嘉林"}]},
    ...     ]
    ... }
    >>> rpt = audit(pe_simple, intervention_points=["2019-04"])
    >>> rpt.verdict
    'PASS'

    >>> # Case 4 — multi-date same policy but single intervention → BLOCKED (PTRN-001)
    >>> pe_stagger = {
    ...     "events": [
    ...         {"effective_date": "2023-04", "policy_id": "联盟集采",
    ...          "eligible_firms": [{"generic_name": "药A", "firm": "X"}]},
    ...         {"effective_date": "2023-06", "policy_id": "联盟集采",
    ...          "eligible_firms": [{"generic_name": "药B", "firm": "Y"}]},
    ...     ]
    ... }
    >>> rpt = audit(pe_stagger, intervention_points=["2023-04"])
    >>> rpt.verdict
    'BLOCKED'

    >>> # Case 5 — staggered + justification provided → PASS_WITH_WARNINGS (not silenced to PASS)
    >>> rpt = audit(pe_stagger, intervention_points=["2023-04"],
    ...             single_intervention_justification="数据颗粒度只到季度，无法分辨")
    >>> rpt.verdict
    'PASS_WITH_WARNINGS'

    >>> # Case 6 — non-overlapping policies but both not in declared → BLOCKED by PTRN-COV
    >>> pe_cov = {
    ...     "events": [
    ...         {"effective_date": "2019-04", "policy_id": "A",
    ...          "eligible_firms": [{"generic_name": "药A", "firm": "X"}]},
    ...         {"effective_date": "2020-01", "policy_id": "B",
    ...          "eligible_firms": [{"generic_name": "药B", "firm": "Y"}]},
    ...     ]
    ... }
    >>> rpt = audit(pe_cov, intervention_points=["2019-04"])
    >>> rpt.verdict
    'BLOCKED'
    >>> any(f.pattern_id == "PTRN-COV" for f in rpt.findings)
    True
    """
    events = policy_events.get("events", [])
    effective_dates = sorted(set(ev["effective_date"] for ev in events))
    declared = list(intervention_points or [])

    findings: List[Finding] = []
    for detector in (
        detect_phased_expansion,      # CRITICAL — overlapping generics across policies
        detect_staggered_rollout,     # CRITICAL — same policy, ≥2 effective dates
        detect_rolling_enrollment,    # WARN — same policy, 6+ months span
        detect_dual_intervention,     # WARN — different policies within 3 months
    ):
        f = detector(events)
        if f:
            findings.append(f)

    # Independent coverage check — catches cases that pass pattern detection but
    # have uncovered effective_dates.
    cov = detect_coverage_gap(events, declared)
    if cov is not None:
        findings.append(cov)

    # Verdict decision:
    #   covers_all → declared intervention_points already model every effective_date
    #                → PASS (any findings become informational)
    #   not covers_all + justification → PASS_WITH_WARNINGS (user acknowledged)
    #   not covers_all + CRITICAL → BLOCKED (unmodeled staggered/phased event)
    #   else → PASS_WITH_WARNINGS
    covers_all = set(declared) >= set(effective_dates)
    has_critical = any(f.severity == "CRITICAL" for f in findings)

    if not findings or covers_all:
        verdict = "PASS"
    elif single_intervention_justification:
        verdict = "PASS_WITH_WARNINGS"
    elif has_critical:
        verdict = "BLOCKED"
    else:
        verdict = "PASS_WITH_WARNINGS"

    return K6Report(
        verdict=verdict,
        findings=findings,
        declared_intervention_points=declared,
        detected_effective_dates=effective_dates,
    )


# ---------------------------------------------------------------- CLI


def _cli(argv: List[str]) -> int:
    """CLI: audit a project directory.

    Usage: check_k6_temporal_validity.py <project_dir> [--output path.json]
    """
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0

    project_dir = Path(argv[0])
    policy_events_path = project_dir / "data" / "policy_events.json"
    harness_path = project_dir / "harness.json"

    if not policy_events_path.exists():
        print(f"[K6] policy_events.json missing at {policy_events_path}", file=sys.stderr)
        return 2
    if not harness_path.exists():
        print(f"[K6] harness.json missing at {harness_path}", file=sys.stderr)
        return 2

    with open(policy_events_path, "r", encoding="utf-8") as fh:
        events = json.load(fh)
    with open(harness_path, "r", encoding="utf-8") as fh:
        harness = json.load(fh)

    # harness may expose intervention_points[] or single intervention_date (v4.1 back-compat)
    inst_vars = harness.get("project", {}).get("instantiated_variables", {})
    ipts = inst_vars.get("intervention_points")
    if not ipts:
        single = inst_vars.get("intervention_date")
        ipts = [single] if single else []
    justification = inst_vars.get("single_intervention_justification")

    report = audit(events, intervention_points=ipts, single_intervention_justification=justification)

    out = json.dumps(report.as_dict(), ensure_ascii=False, indent=2)
    output_idx = next((i for i, a in enumerate(argv) if a == "--output"), None)
    if output_idx is not None and output_idx + 1 < len(argv):
        Path(argv[output_idx + 1]).write_text(out, encoding="utf-8")
    else:
        print(out)

    return 0 if report.verdict != "BLOCKED" else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "selftest":
        import doctest
        failures, tests = doctest.testmod(verbose=False)
        print(f"check_k6_temporal_validity.py — {tests - failures}/{tests} doctests passed")
        sys.exit(1 if failures else 0)
    sys.exit(_cli(args))
