#!/usr/bin/env python3
"""
check_m3_json_compliance.py — E5-M3: JSON Parse Compliance (Batch)

Validates that ALL JSON output files in the pipeline pass json.loads().
100% compliance required; <80% triggers escalation to blocking.

Usage:
    python3 check_m3_json_compliance.py <project_dir>
    python3 check_m3_json_compliance.py selftest

    >>> import json, os, tempfile
    >>> d = tempfile.mkdtemp()
    >>> dd = os.path.join(d, 'data')
    >>> os.makedirs(dd)
    >>> with open(os.path.join(dd, 'good.json'), 'w') as f:
    ...     json.dump({"key": "value"}, f)
    >>> with open(os.path.join(dd, 'bad.json'), 'w') as f:
    ...     _ = f.write('{invalid json}}}')
    >>> checker = JsonComplianceChecker(d)
    >>> report = checker.run_all()
    >>> report['status']
    'FAIL'
    >>> report['compliance_pct'] == 50.0
    True
    >>> import shutil; shutil.rmtree(d)
"""

import json
import os
import sys
from typing import Any, Dict, List


PASS_THRESHOLD = 1.0       # 100%
ESCALATION_THRESHOLD = 0.8  # <80% → blocking


class JsonComplianceChecker:
    """
    E5-M3: Batch JSON parse compliance.

    >>> import os, tempfile, shutil, json
    >>> d = tempfile.mkdtemp()
    >>> dd = os.path.join(d, 'data')
    >>> os.makedirs(dd)
    >>> with open(os.path.join(dd, 'ok.json'), 'w') as f:
    ...     json.dump([], f)
    >>> c = JsonComplianceChecker(d)
    >>> c.run_all()['status']
    'PASS'
    >>> shutil.rmtree(d)
    """

    def __init__(self, project_dir: str):
        self.project_dir = project_dir

    def _find_json_files(self) -> List[str]:
        """Recursively find all .json files in project data/."""
        json_files = []
        data_dir = os.path.join(self.project_dir, "data")
        if not os.path.isdir(data_dir):
            return json_files
        for root, dirs, files in os.walk(data_dir):
            # Skip __pycache__ and hidden dirs
            dirs[:] = [d for d in dirs if not d.startswith((".", "__"))]
            for fname in sorted(files):
                if fname.endswith(".json"):
                    json_files.append(os.path.join(root, fname))
        return json_files

    def check_all_json(self) -> List[Dict[str, Any]]:
        """
        Validate every JSON file.

        >>> import os, tempfile, shutil, json
        >>> d = tempfile.mkdtemp()
        >>> dd = os.path.join(d, 'data')
        >>> os.makedirs(dd)
        >>> with open(os.path.join(dd, 'valid.json'), 'w') as f:
        ...     json.dump({"a": 1}, f)
        >>> c = JsonComplianceChecker(d)
        >>> c.check_all_json()
        []
        >>> shutil.rmtree(d)
        """
        findings = []
        for fpath in self._find_json_files():
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    json.load(f)
            except json.JSONDecodeError as e:
                findings.append({
                    "err_id": "E5-M3",
                    "file": fpath,
                    "detail": f"JSON parse error: {e.msg} at line {e.lineno}",
                    "severity": "CRITICAL",
                })
            except Exception as e:
                findings.append({
                    "err_id": "E5-M3",
                    "file": fpath,
                    "detail": f"File read error: {str(e)}",
                    "severity": "CRITICAL",
                })
        return findings

    def run_all(self) -> Dict[str, Any]:
        """
        Run JSON compliance check with escalation logic.

        >>> import os, tempfile, shutil, json
        >>> d = tempfile.mkdtemp()
        >>> dd = os.path.join(d, 'data')
        >>> os.makedirs(dd)
        >>> for i in range(5):
        ...     with open(os.path.join(dd, f'f{i}.json'), 'w') as f:
        ...         json.dump({}, f)
        >>> c = JsonComplianceChecker(d)
        >>> r = c.run_all()
        >>> r['compliance_pct']
        100.0
        >>> r['escalation']
        'none'
        >>> shutil.rmtree(d)
        """
        all_json = self._find_json_files()
        total = len(all_json)
        findings = self.check_all_json()
        failed = len(findings)
        passed = total - failed

        compliance_pct = round(passed / total * 100, 1) if total > 0 else 100.0
        compliance_ratio = passed / total if total > 0 else 1.0

        escalation = "none"
        if compliance_ratio < ESCALATION_THRESHOLD:
            escalation = "BLOCKING — compliance < 80%"
        elif compliance_ratio < PASS_THRESHOLD:
            escalation = "WARNING — compliance < 100%"

        return {
            "check_id": "E5-M3",
            "check_name": "JSON 解析合规 (批量)",
            "status": "PASS" if failed == 0 else "FAIL",
            "total_files": total,
            "passed": passed,
            "failed": failed,
            "compliance_pct": compliance_pct,
            "escalation": escalation,
            "total_findings": failed,
            "critical": failed,
            "warnings": 0,
            "findings": findings,
        }


def _cli():
    if len(sys.argv) < 2:
        print("Usage: check_m3_json_compliance.py <project_dir>")
        print("       check_m3_json_compliance.py selftest")
        sys.exit(1)
    if sys.argv[1] == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)
    checker = JsonComplianceChecker(sys.argv[1])
    report = checker.run_all()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    _cli()
