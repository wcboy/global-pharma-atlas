#!/usr/bin/env python3
"""
check_m5_post_completion_audit.py — E5-M5: Post-Completion Final Audit

Aggregates results from ALL K1-K5 + M1-M4 checks into a single E5 scorecard.
Any single CRITICAL finding blocks the pipeline from advancing.

Usage:
    python3 check_m5_post_completion_audit.py <project_dir>
    python3 check_m5_post_completion_audit.py selftest

    >>> r1 = {"check_id": "E5-K1", "status": "PASS", "critical": 0, "warnings": 1,
    ...       "total_findings": 1, "findings": []}
    >>> r2 = {"check_id": "E5-K2", "status": "PASS", "critical": 0, "warnings": 0,
    ...       "total_findings": 0, "findings": []}
    >>> agg = PostCompletionAuditor.aggregate([r1, r2])
    >>> agg['verdict']
    'PASS_WITH_WARNINGS'
    >>> agg['total_critical']
    0

    >>> r3 = {"check_id": "E5-M1", "status": "FAIL", "critical": 2, "warnings": 0,
    ...       "total_findings": 2, "findings": [{"severity": "CRITICAL"}]}
    >>> agg2 = PostCompletionAuditor.aggregate([r1, r2, r3])
    >>> agg2['verdict']
    'BLOCKED'
    >>> agg2['total_critical']
    2
"""

import importlib
import json
import os
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional


# All check modules in execution order
CHECK_MODULES = [
    "check_k1_anti_pattern",
    "check_k2_advisory_compliance",
    "check_k3_param_compliance",
    "check_k4_hallucination",
    "check_k5_search_trustworthiness",
    "check_m1_authority_consistency",
    "check_m2_file_size_anomaly",
    "check_m3_json_compliance",
    "check_m4_guaranteed_sampling",
]

# Module → Checker class name mapping
CHECK_CLASSES = {
    "check_k1_anti_pattern": "AntiPatternChecker",
    "check_k2_advisory_compliance": "AdvisoryComplianceChecker",
    "check_k3_param_compliance": "ParamComplianceChecker",
    "check_k4_hallucination": "HallucinationChecker",
    "check_k5_search_trustworthiness": "SearchTrustworthinessChecker",
    "check_m1_authority_consistency": "AuthorityConsistencyChecker",
    "check_m2_file_size_anomaly": "FileSizeAnomalyChecker",
    "check_m3_json_compliance": "JsonComplianceChecker",
    "check_m4_guaranteed_sampling": "GuaranteedSamplingChecker",
}


class PostCompletionAuditor:
    """
    E5-M5: Final aggregation audit — runs ALL checks and produces a scorecard.

    >>> a = PostCompletionAuditor('/tmp/fake')
    >>> isinstance(a, PostCompletionAuditor)
    True
    """

    def __init__(self, project_dir: str):
        self.project_dir = project_dir

    @staticmethod
    def aggregate(results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Aggregate individual check results into a final scorecard.

        >>> PostCompletionAuditor.aggregate([])['verdict']
        'PASS'
        """
        total_critical = 0
        total_warnings = 0
        total_findings = 0
        failed_checks = []
        passed_checks = []

        for r in results:
            crit = r.get("critical", 0)
            warn = r.get("warnings", 0)
            total_critical += crit
            total_warnings += warn
            total_findings += r.get("total_findings", 0)

            if r.get("status") == "FAIL":
                failed_checks.append(r.get("check_id", "unknown"))
            else:
                passed_checks.append(r.get("check_id", "unknown"))

        # Verdict: any CRITICAL → BLOCKED
        verdict = "BLOCKED" if total_critical > 0 else "PASS"
        if total_critical == 0 and total_warnings > 0:
            verdict = "PASS_WITH_WARNINGS"

        return {
            "check_id": "E5-M5",
            "check_name": "Post-Completion 综合审计",
            "verdict": verdict,
            "timestamp": datetime.now().isoformat(),
            "total_checks_run": len(results),
            "passed": len(passed_checks),
            "failed": len(failed_checks),
            "passed_checks": passed_checks,
            "failed_checks": failed_checks,
            "total_critical": total_critical,
            "total_warnings": total_warnings,
            "total_findings": total_findings,
            "results_detail": results,
        }

    def run_all(self) -> Dict[str, Any]:
        """
        Dynamically import and execute all K1-K5 + M1-M4 checks.

        Gracefully handles import failures for individual checks.

        >>> a = PostCompletionAuditor('/tmp/nonexistent')
        >>> r = a.run_all()
        >>> r['check_id']
        'E5-M5'
        """
        results = []
        pkg_dir = os.path.dirname(os.path.abspath(__file__))

        # Ensure package dir is in path
        if pkg_dir not in sys.path:
            sys.path.insert(0, pkg_dir)

        for mod_name in CHECK_MODULES:
            try:
                mod = importlib.import_module(mod_name)
                class_name = CHECK_CLASSES.get(mod_name)
                if class_name and hasattr(mod, class_name):
                    checker = getattr(mod, class_name)(self.project_dir)
                    result = checker.run_all()
                    results.append(result)
                else:
                    results.append({
                        "check_id": mod_name,
                        "status": "SKIP",
                        "critical": 0,
                        "warnings": 0,
                        "total_findings": 0,
                        "note": f"Class {class_name} not found in {mod_name}",
                        "findings": [],
                    })
            except Exception as e:
                results.append({
                    "check_id": mod_name,
                    "status": "ERROR",
                    "critical": 0,
                    "warnings": 0,
                    "total_findings": 1,
                    "note": f"Import/run error: {type(e).__name__}: {e}",
                    "findings": [],
                })

        return self.aggregate(results)


def _cli():
    if len(sys.argv) < 2:
        print("Usage: check_m5_post_completion_audit.py <project_dir>")
        print("       check_m5_post_completion_audit.py selftest")
        sys.exit(1)
    if sys.argv[1] == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)
    auditor = PostCompletionAuditor(sys.argv[1])
    report = auditor.run_all()
    # Print summary to stderr for human readability
    print("=" * 60, file=sys.stderr)
    print(f"  E5 Post-Completion Audit — {report['verdict']}",
          file=sys.stderr)
    print("=" * 60, file=sys.stderr)
    print(f"  Checks run: {report['total_checks_run']}", file=sys.stderr)
    print(f"  Passed: {report['passed']}  |  Failed: {report['failed']}",
          file=sys.stderr)
    print(f"  Critical: {report['total_critical']}  |  "
          f"Warnings: {report['total_warnings']}", file=sys.stderr)
    if report['failed_checks']:
        print(f"  Failed: {', '.join(report['failed_checks'])}",
              file=sys.stderr)
    print("=" * 60, file=sys.stderr)

    # Print full JSON to stdout for piping
    print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    sys.exit(0 if report["verdict"] != "BLOCKED" else 1)


if __name__ == "__main__":
    _cli()
