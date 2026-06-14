#!/usr/bin/env python3
"""
check_m2_file_size_anomaly.py — E5-M2: File Size Distribution Anomaly

Detects abnormally small or empty files in the cleaned data directory.
Uses dual-threshold from ERR-005: <200B → CRITICAL, <2000B → WARNING.

Usage:
    python3 check_m2_file_size_anomaly.py <project_dir>
    python3 check_m2_file_size_anomaly.py selftest

    >>> import os, tempfile, shutil
    >>> d = tempfile.mkdtemp()
    >>> cd = os.path.join(d, 'data', 'cleaned')
    >>> os.makedirs(cd)
    >>> with open(os.path.join(cd, 'empty.md'), 'w') as f:
    ...     _ = f.write('')
    >>> with open(os.path.join(cd, 'tiny.md'), 'w') as f:
    ...     _ = f.write('x' * 100)
    >>> with open(os.path.join(cd, 'small.md'), 'w') as f:
    ...     _ = f.write('y' * 1500)
    >>> with open(os.path.join(cd, 'normal.md'), 'w') as f:
    ...     _ = f.write('z' * 5000)
    >>> checker = FileSizeAnomalyChecker(d)
    >>> report = checker.run_all()
    >>> report['status']
    'FAIL'
    >>> report['critical']
    2
    >>> report['warnings']
    1
    >>> shutil.rmtree(d)
"""

import json
import os
import sys
from typing import Any, Dict, List


CRITICAL_THRESHOLD = 200    # bytes
WARN_THRESHOLD = 2000       # bytes


class FileSizeAnomalyChecker:
    """
    E5-M2: Batch file size anomaly detection.

    >>> import os, tempfile, shutil
    >>> d = tempfile.mkdtemp()
    >>> os.makedirs(os.path.join(d, 'data', 'cleaned'))
    >>> c = FileSizeAnomalyChecker(d)
    >>> c.run_all()['status']
    'PASS'
    >>> shutil.rmtree(d)
    """

    def __init__(self, project_dir: str):
        self.project_dir = project_dir
        self.cleaned_dir = os.path.join(project_dir, "data", "cleaned")

    def check_sizes(self) -> List[Dict[str, Any]]:
        """
        Scan all .md files and flag anomalies.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> cd = os.path.join(d, 'data', 'cleaned')
        >>> os.makedirs(cd)
        >>> with open(os.path.join(cd, 'ok.md'), 'w') as f:
        ...     _ = f.write('content ' * 500)
        >>> c = FileSizeAnomalyChecker(d)
        >>> c.check_sizes()
        []
        >>> shutil.rmtree(d)
        """
        findings = []
        if not os.path.isdir(self.cleaned_dir):
            return findings

        sizes = []
        for fname in sorted(os.listdir(self.cleaned_dir)):
            if not fname.endswith(".md"):
                continue
            fpath = os.path.join(self.cleaned_dir, fname)
            fsize = os.path.getsize(fpath)
            sizes.append((fname, fsize))

            if fsize < CRITICAL_THRESHOLD:
                findings.append({
                    "err_id": "E5-M2",
                    "file": fname,
                    "size_bytes": fsize,
                    "detail": f"{fname}: {fsize}B < {CRITICAL_THRESHOLD}B",
                    "severity": "CRITICAL",
                })
            elif fsize < WARN_THRESHOLD:
                findings.append({
                    "err_id": "E5-M2",
                    "file": fname,
                    "size_bytes": fsize,
                    "detail": f"{fname}: {fsize}B < {WARN_THRESHOLD}B (转发/公告?)",
                    "severity": "WARNING",
                })

        # Statistical outlier: any file < 10% of median
        if len(sizes) >= 5:
            sorted_sizes = sorted(s[1] for s in sizes)
            median = sorted_sizes[len(sorted_sizes) // 2]
            if median > 0:
                for fname, fsize in sizes:
                    if fsize < median * 0.1 and fsize >= CRITICAL_THRESHOLD:
                        # Already flagged above if < thresholds;
                        # add statistical note only for otherwise-OK files
                        existing = [f for f in findings if f["file"] == fname]
                        if not existing:
                            findings.append({
                                "err_id": "E5-M2",
                                "file": fname,
                                "size_bytes": fsize,
                                "detail": f"{fname}: {fsize}B is <10% of "
                                          f"median {median}B — statistical outlier",
                                "severity": "WARNING",
                            })

        return findings

    def run_all(self) -> Dict[str, Any]:
        """
        Execute file size anomaly check.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> os.makedirs(os.path.join(d, 'data', 'cleaned'))
        >>> c = FileSizeAnomalyChecker(d)
        >>> r = c.run_all()
        >>> r['check_id']
        'E5-M2'
        >>> shutil.rmtree(d)
        """
        findings = self.check_sizes()
        critical = sum(1 for f in findings if f["severity"] == "CRITICAL")
        return {
            "check_id": "E5-M2",
            "check_name": "文件大小分布异常检测",
            "status": "FAIL" if critical > 0 else "PASS",
            "total_findings": len(findings),
            "critical": critical,
            "warnings": len(findings) - critical,
            "findings": findings,
        }


def _cli():
    if len(sys.argv) < 2:
        print("Usage: check_m2_file_size_anomaly.py <project_dir>")
        print("       check_m2_file_size_anomaly.py selftest")
        sys.exit(1)
    if sys.argv[1] == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)
    checker = FileSizeAnomalyChecker(sys.argv[1])
    report = checker.run_all()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    _cli()
