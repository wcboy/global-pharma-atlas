#!/usr/bin/env python3
"""
check_k2_advisory_compliance.py — E5-K2: Pre-brief Advisory Compliance

Checks whether sub-experts followed high-priority warnings from their
advisory_{stage_id}.md pre-brief documents.

Implementation:
    1. Parse advisory docs for WARNING/CRITICAL markers
    2. Check if corresponding artifacts exist (evidence of compliance)
    3. Flag any ignored high-priority warnings

Usage:
    python3 check_k2_advisory_compliance.py <ievbp_root> [--stage S1|S2|all]
    python3 check_k2_advisory_compliance.py selftest

    >>> import os, tempfile, json
    >>> d = tempfile.mkdtemp()
    >>> ad = os.path.join(d, 'advisory')
    >>> os.makedirs(ad)
    >>> with open(os.path.join(ad, 'advisory_S1.md'), 'w') as f:
    ...     _ = f.write('[WARNING:W001] Check file sizes > 200B\\n'
    ...                  '[WARNING:W002] Verify .gov.cn source ratio\\n')
    >>> checker = AdvisoryComplianceChecker(d)
    >>> warnings = checker.parse_advisory("S1")
    >>> len(warnings)
    2
    >>> warnings[0]['warning_id']
    'W001'
    >>> import shutil; shutil.rmtree(d)
"""

import json
import os
import re
import sys
from typing import Any, Dict, List


# Pattern for advisory markers: [WARNING:WXXX] or [CRITICAL:CXXX]
ADVISORY_PATTERN = re.compile(
    r'\[(WARNING|CRITICAL):([A-Z]\d{3})\]\s*(.*)',
)


class AdvisoryComplianceChecker:
    """
    Checks that advisory pre-brief warnings were followed.

    >>> import os, tempfile, shutil
    >>> d = tempfile.mkdtemp()
    >>> os.makedirs(os.path.join(d, 'advisory'))
    >>> c = AdvisoryComplianceChecker(d)
    >>> r = c.run_all()
    >>> r['check_id']
    'E5-K2'
    >>> shutil.rmtree(d)
    """

    def __init__(self, ievbp_root: str):
        self.ievbp_root = ievbp_root
        self.advisory_dir = os.path.join(ievbp_root, "advisory")

    def parse_advisory(self, stage_id_short: str) -> List[Dict[str, Any]]:
        """
        Parse warning markers from advisory_{stage_id}.md.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> ad = os.path.join(d, 'advisory')
        >>> os.makedirs(ad)
        >>> with open(os.path.join(ad, 'advisory_S2.md'), 'w') as f:
        ...     _ = f.write('[CRITICAL:C001] Must preserve HTML tables\\n')
        >>> c = AdvisoryComplianceChecker(d)
        >>> w = c.parse_advisory("S2")
        >>> w[0]['severity']
        'CRITICAL'
        >>> shutil.rmtree(d)
        """
        fname = f"advisory_{stage_id_short}.md"
        fpath = os.path.join(self.advisory_dir, fname)
        warnings = []
        if not os.path.isfile(fpath):
            return warnings

        with open(fpath, "r", encoding="utf-8") as f:
            for line in f:
                m = ADVISORY_PATTERN.search(line)
                if m:
                    warnings.append({
                        "severity": m.group(1),
                        "warning_id": m.group(2),
                        "message": m.group(3).strip(),
                        "stage": stage_id_short,
                    })
        return warnings

    def check_stage(self, stage_id_short: str) -> List[Dict[str, Any]]:
        """
        Check a single stage's advisory compliance.

        Returns findings for any advisory warnings that appear to be ignored
        (heuristic: check if corresponding evidence/log mentions the warning ID).

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> os.makedirs(os.path.join(d, 'advisory'))
        >>> c = AdvisoryComplianceChecker(d)
        >>> c.check_stage("S9")  # nonexistent stage
        []
        >>> shutil.rmtree(d)
        """
        warnings = self.parse_advisory(stage_id_short)
        if not warnings:
            return []

        # Check if the IEVBP root contains any evidence of each warning being addressed
        # Look in log.md and stage output directories
        evidence_sources = []
        log_path = os.path.join(self.ievbp_root, "tasks", "framework-hardening-v5", "log.md")
        if os.path.isfile(log_path):
            with open(log_path, "r", encoding="utf-8") as f:
                evidence_sources.append(f.read())

        # Aggregate all text for search
        evidence_text = "\n".join(evidence_sources).upper()

        findings = []
        for w in warnings:
            wid = w["warning_id"]
            # If the warning ID is not mentioned anywhere in evidence, flag it
            if wid not in evidence_text:
                findings.append({
                    "err_id": "E5-K2",
                    "advisory_stage": stage_id_short,
                    "warning_id": wid,
                    "severity": w["severity"],
                    "detail": f"Advisory {w['severity']}:{wid} "
                              f"appears unaddressed: {w['message']}",
                })

        return findings

    def run_all(self, stage: str = "all") -> Dict[str, Any]:
        """
        Run advisory compliance check for all or specific stages.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> os.makedirs(os.path.join(d, 'advisory'))
        >>> c = AdvisoryComplianceChecker(d)
        >>> r = c.run_all()
        >>> r['status']
        'PASS'
        >>> shutil.rmtree(d)
        """
        all_findings: List[Dict] = []
        stages = ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7"]
        if stage != "all":
            stages = [stage]

        for s in stages:
            all_findings.extend(self.check_stage(s))

        critical_count = sum(
            1 for f in all_findings if f.get("severity") == "CRITICAL"
        )

        return {
            "check_id": "E5-K2",
            "check_name": "Pre-brief 遵循度",
            "status": "FAIL" if critical_count > 0 else "PASS",
            "total_findings": len(all_findings),
            "critical": critical_count,
            "warnings": len(all_findings) - critical_count,
            "findings": all_findings,
        }


def _cli():
    if len(sys.argv) < 2:
        print("Usage: check_k2_advisory_compliance.py <ievbp_root> [--stage S1]")
        print("       check_k2_advisory_compliance.py selftest")
        sys.exit(1)
    if sys.argv[1] == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)
    stage = "all"
    if "--stage" in sys.argv:
        idx = sys.argv.index("--stage")
        if idx + 1 < len(sys.argv):
            stage = sys.argv[idx + 1]
    checker = AdvisoryComplianceChecker(sys.argv[1])
    report = checker.run_all(stage)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    _cli()
