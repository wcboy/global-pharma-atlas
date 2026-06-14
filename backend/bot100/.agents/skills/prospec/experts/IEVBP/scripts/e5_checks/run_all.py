#!/usr/bin/env python3
"""
run_all.py — E5 Quality Gate Suite Runner

Orchestrates ALL 10 E5 checks (K1-K5 + M1-M5) and outputs a single
JSON scorecard. M5 internally aggregates all K+M results.

Usage:
    python3 run_all.py <project_dir>
    python3 run_all.py <project_dir> --verbose
    python3 run_all.py <project_dir> --output report.json
    python3 run_all.py selftest
"""

import json
import os
import sys
from datetime import datetime


def _add_self_to_path():
    """Ensure this package is importable."""
    pkg_dir = os.path.dirname(os.path.abspath(__file__))
    if pkg_dir not in sys.path:
        sys.path.insert(0, pkg_dir)


def run_full_audit(project_dir: str) -> dict:
    """
    Run the complete E5 audit suite via M5 aggregator.

    Returns the M5 scorecard dict.
    """
    _add_self_to_path()
    from check_m5_post_completion_audit import PostCompletionAuditor
    auditor = PostCompletionAuditor(project_dir)
    return auditor.run_all()


def _print_banner(report: dict, file=sys.stderr):
    """Print a human-readable summary banner."""
    verdict = report.get("verdict", "UNKNOWN")
    v_emoji = {"PASS": "✅", "PASS_WITH_WARNINGS": "⚠️", "BLOCKED": "❌"}
    emoji = v_emoji.get(verdict, "❓")

    print("", file=file)
    print("╔══════════════════════════════════════════════════════════╗",
          file=file)
    print(f"║  E5 Quality Gate Suite  —  {emoji} {verdict:^20s}       ║",
          file=file)
    print("╠══════════════════════════════════════════════════════════╣",
          file=file)
    print(f"║  Total checks:  {report.get('total_checks_run', 0):<10d}"
          f"Passed: {report.get('passed', 0):<10d}"
          f"Failed: {report.get('failed', 0):<5d} ║", file=file)
    print(f"║  Critical:      {report.get('total_critical', 0):<10d}"
          f"Warnings: {report.get('total_warnings', 0):<10d}         ║",
          file=file)
    print("╠══════════════════════════════════════════════════════════╣",
          file=file)

    for r in report.get("results_detail", []):
        cid = r.get("check_id", "???")
        status = r.get("status", "?")
        s_emoji = {"PASS": "✓", "FAIL": "✗", "SKIP": "—", "ERROR": "!"}
        icon = s_emoji.get(status, "?")
        label = r.get("check_name", cid)
        c = r.get("critical", 0)
        w = r.get("warnings", 0)
        detail = f"C:{c} W:{w}" if c or w else ""
        print(f"║  [{icon}] {cid:<8s} {label:<28s} {detail:>12s}  ║",
              file=file)

    print("╚══════════════════════════════════════════════════════════╝",
          file=file)
    print("", file=file)


def _cli():
    if len(sys.argv) < 2:
        print("Usage: run_all.py <project_dir> [--verbose] [--output FILE]")
        print("       run_all.py selftest")
        sys.exit(1)

    if sys.argv[1] == "selftest":
        # Run all individual selftests
        _add_self_to_path()
        scripts = [
            "check_k1_anti_pattern", "check_k2_advisory_compliance",
            "check_k3_param_compliance", "check_k4_hallucination",
            "check_k5_search_trustworthiness",
            "check_m1_authority_consistency", "check_m2_file_size_anomaly",
            "check_m3_json_compliance", "check_m4_guaranteed_sampling",
            "check_m5_post_completion_audit",
        ]
        total_tests = 0
        total_failures = 0
        import doctest
        for mod_name in scripts:
            try:
                mod = __import__(mod_name)
                result = doctest.testmod(mod, verbose=False)
                total_tests += result.attempted
                total_failures += result.failed
                icon = "✓" if result.failed == 0 else "✗"
                print(f"  [{icon}] {mod_name}: "
                      f"{result.attempted} tests, {result.failed} failures")
            except Exception as e:
                print(f"  [!] {mod_name}: import error — {e}")
                total_failures += 1

        print(f"\nTotal: {total_tests} tests, {total_failures} failures")
        sys.exit(0 if total_failures == 0 else 1)

    project_dir = sys.argv[1]
    verbose = "--verbose" in sys.argv

    # Find --output file
    output_file = None
    for i, arg in enumerate(sys.argv):
        if arg == "--output" and i + 1 < len(sys.argv):
            output_file = sys.argv[i + 1]

    report = run_full_audit(project_dir)
    _print_banner(report)

    json_str = json.dumps(report, indent=2, ensure_ascii=False, default=str)

    if output_file:
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(json_str)
        print(f"Report saved to: {output_file}", file=sys.stderr)
    else:
        print(json_str)

    # Exit code: 0 = PASS, 1 = BLOCKED
    sys.exit(0 if report["verdict"] != "BLOCKED" else 1)


if __name__ == "__main__":
    _cli()
