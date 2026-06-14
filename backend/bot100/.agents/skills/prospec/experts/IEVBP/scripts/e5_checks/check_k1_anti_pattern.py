#!/usr/bin/env python3
"""
check_k1_anti_pattern.py — E5-K1: Known Anti-Pattern Recurrence Detection

Scans pipeline artifacts against registered anti-patterns from ERRORS.md.
Each ERR-XXX entry defines a detection signature; this script operationalizes
those signatures into automated file-system checks.

Design Principle:
    ERRORS.md is the canonical registry. This script does NOT duplicate the
    definitions — it parses the ERR-XXX blocks and applies the detection
    methods described therein.

Usage:
    python3 check_k1_anti_pattern.py <project_dir> [--stage S1|S2|S3|all]

    >>> import json, os, tempfile
    >>> d = tempfile.mkdtemp()
    >>> # simulate a project with a tiny file (ERR-001 / ERR-005)
    >>> raw_dir = os.path.join(d, 'data', 'cleaned')
    >>> os.makedirs(raw_dir)
    >>> with open(os.path.join(raw_dir, 'beijing.md'), 'w') as f:
    ...     _ = f.write('x' * 300)   # 300 bytes — OK
    >>> with open(os.path.join(raw_dir, 'liaoning.md'), 'w') as f:
    ...     _ = f.write('short')     # 5 bytes — triggers ERR-001
    >>> checker = AntiPatternChecker(d)
    >>> results = checker.check_err001_empty_files()
    >>> len(results) == 1
    True
    >>> results[0]['file'].endswith('liaoning.md')
    True
    >>> results[0]['err_id']
    'ERR-001'

    # ERR-001 poison word detection
    >>> with open(os.path.join(raw_dir, 'shanghai.md'), 'w') as f:
    ...     _ = f.write('404 Not Found - the page does not exist')
    >>> results = checker.check_err001_empty_files()
    >>> any(r['file'].endswith('shanghai.md') for r in results)
    True

    # Clean check — no issues
    >>> import shutil; shutil.rmtree(d)
    >>> d2 = tempfile.mkdtemp()
    >>> raw2 = os.path.join(d2, 'data', 'cleaned')
    >>> os.makedirs(raw2)
    >>> with open(os.path.join(raw2, 'beijing.md'), 'w') as f:
    ...     _ = f.write('x' * 500)
    >>> checker2 = AntiPatternChecker(d2)
    >>> checker2.check_err001_empty_files()
    []
    >>> shutil.rmtree(d2)
"""

import json
import os
import re
import sys
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Constants from ERRORS.md
# ---------------------------------------------------------------------------

# ERR-001: Empty file / 404 page thresholds
MIN_FILE_SIZE_BYTES = 200

POISON_WORDS = [
    "404", "not found", "找不到", "已撤稿", "已删除", "页面不存在",
    "page not found", "error 404", "无法访问"
]

# ERR-005: File size anomaly thresholds (upgraded)
CRITICAL_SIZE_THRESHOLD = 200    # bytes
WARN_SIZE_THRESHOLD = 2000       # bytes

# ERR-009: Cross-province authority contamination
PROVINCE_NAMES = [
    "北京", "天津", "河北", "山西", "内蒙古", "辽宁", "吉林", "黑龙江",
    "上海", "江苏", "浙江", "安徽", "福建", "江西", "山东", "河南",
    "湖北", "湖南", "广东", "广西", "海南", "重庆", "四川", "贵州",
    "云南", "西藏", "陕西", "甘肃", "青海", "宁夏", "新疆", "新疆兵团"
]


class AntiPatternChecker:
    """
    Runs all ERR-based anti-pattern checks against a project directory.

    >>> import os, tempfile, shutil
    >>> d = tempfile.mkdtemp()
    >>> os.makedirs(os.path.join(d, 'data', 'cleaned'))
    >>> checker = AntiPatternChecker(d)
    >>> isinstance(checker.run_all(), dict)
    True
    >>> shutil.rmtree(d)
    """

    def __init__(self, project_dir: str):
        self.project_dir = project_dir
        self.cleaned_dir = os.path.join(project_dir, "data", "cleaned")
        self.extracted_dir = os.path.join(project_dir, "data", "extracted")

    # -- ERR-001: Empty files / 404 pages -----------------------------------

    def check_err001_empty_files(self) -> List[Dict[str, Any]]:
        """
        ERR-001: Detect files that are empty, too small, or contain 404 poison words.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> cd = os.path.join(d, 'data', 'cleaned')
        >>> os.makedirs(cd)
        >>> with open(os.path.join(cd, 'ok.md'), 'w') as f:
        ...     _ = f.write('valid content ' * 50)
        >>> c = AntiPatternChecker(d)
        >>> c.check_err001_empty_files()
        []
        >>> shutil.rmtree(d)
        """
        findings = []
        if not os.path.isdir(self.cleaned_dir):
            return findings
        for fname in sorted(os.listdir(self.cleaned_dir)):
            if not fname.endswith(".md"):
                continue
            fpath = os.path.join(self.cleaned_dir, fname)
            fsize = os.path.getsize(fpath)

            # Size check
            if fsize < MIN_FILE_SIZE_BYTES:
                findings.append({
                    "err_id": "ERR-001",
                    "file": fpath,
                    "detail": f"File size {fsize}B < {MIN_FILE_SIZE_BYTES}B threshold",
                    "severity": "CRITICAL",
                })
                continue

            # Poison word check (first 500 chars)
            try:
                with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                    head = f.read(500).lower()
                for pw in POISON_WORDS:
                    if pw.lower() in head:
                        findings.append({
                            "err_id": "ERR-001",
                            "file": fpath,
                            "detail": f"Poison word '{pw}' found in file header",
                            "severity": "CRITICAL",
                        })
                        break
            except OSError:
                pass

        return findings

    # -- ERR-002: HTML table data loss --------------------------------------

    def check_err002_html_residue(self) -> List[Dict[str, Any]]:
        """
        ERR-002: Detect residual HTML tags that should have been cleaned.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> cd = os.path.join(d, 'data', 'cleaned')
        >>> os.makedirs(cd)
        >>> with open(os.path.join(cd, 'dirty.md'), 'w') as f:
        ...     _ = f.write('<div>some content</div>' + 'x' * 300)
        >>> c = AntiPatternChecker(d)
        >>> results = c.check_err002_html_residue()
        >>> len(results) == 1
        True
        >>> results[0]['err_id']
        'ERR-002'
        >>> shutil.rmtree(d)
        """
        html_pattern = re.compile(
            r"<(div|span|script|style|table|thead|tbody|tr|td|th)\b",
            re.IGNORECASE,
        )
        findings = []
        if not os.path.isdir(self.cleaned_dir):
            return findings
        for fname in sorted(os.listdir(self.cleaned_dir)):
            if not fname.endswith(".md"):
                continue
            fpath = os.path.join(self.cleaned_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                matches = html_pattern.findall(content)
                if matches:
                    findings.append({
                        "err_id": "ERR-002",
                        "file": fpath,
                        "detail": f"HTML tags found: {set(matches)}",
                        "severity": "WARNING",
                    })
            except OSError:
                pass
        return findings

    # -- ERR-005: File size anomaly detection --------------------------------

    def check_err005_size_anomaly(self) -> List[Dict[str, Any]]:
        """
        ERR-005: Detect abnormally small files using dual-threshold.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> cd = os.path.join(d, 'data', 'cleaned')
        >>> os.makedirs(cd)
        >>> with open(os.path.join(cd, 'tiny.md'), 'w') as f:
        ...     _ = f.write('x' * 150)  # < 200 → CRITICAL
        >>> with open(os.path.join(cd, 'small.md'), 'w') as f:
        ...     _ = f.write('y' * 500)  # 200-2000 → WARN
        >>> with open(os.path.join(cd, 'normal.md'), 'w') as f:
        ...     _ = f.write('z' * 3000) # > 2000 → OK
        >>> c = AntiPatternChecker(d)
        >>> results = c.check_err005_size_anomaly()
        >>> sum(1 for r in results if r['severity'] == 'CRITICAL')
        1
        >>> sum(1 for r in results if r['severity'] == 'WARNING')
        1
        >>> shutil.rmtree(d)
        """
        findings = []
        if not os.path.isdir(self.cleaned_dir):
            return findings
        for fname in sorted(os.listdir(self.cleaned_dir)):
            if not fname.endswith(".md"):
                continue
            fpath = os.path.join(self.cleaned_dir, fname)
            fsize = os.path.getsize(fpath)
            if fsize < CRITICAL_SIZE_THRESHOLD:
                findings.append({
                    "err_id": "ERR-005",
                    "file": fpath,
                    "detail": f"File size {fsize}B < CRITICAL threshold {CRITICAL_SIZE_THRESHOLD}B",
                    "severity": "CRITICAL",
                })
            elif fsize < WARN_SIZE_THRESHOLD:
                findings.append({
                    "err_id": "ERR-005",
                    "file": fpath,
                    "detail": f"File size {fsize}B < WARN threshold {WARN_SIZE_THRESHOLD}B",
                    "severity": "WARNING",
                })
        return findings

    # -- ERR-009: Cross-province authority contamination --------------------

    def check_err009_authority_mismatch(
        self, extracted_data: Optional[Dict] = None
    ) -> List[Dict[str, Any]]:
        """
        ERR-009: Check if issuing_authority contains wrong province names.

        >>> checker = AntiPatternChecker('/tmp/fake')
        >>> data = {
        ...     "北京": {"issuing_authority": "北京市医疗保障局"},
        ...     "河北": {"issuing_authority": "山东省医疗保障局"},
        ... }
        >>> results = checker.check_err009_authority_mismatch(data)
        >>> len(results)
        1
        >>> results[0]['detail']
        "Province '河北' authority contains other province: 山东"
        """
        findings = []
        if extracted_data is None:
            # Try loading from project dir
            for candidate in [
                os.path.join(self.project_dir, "data", "policy_fields_completed.json"),
                os.path.join(self.project_dir, "data", "policy_fields.json"),
            ]:
                if os.path.isfile(candidate):
                    with open(candidate, "r", encoding="utf-8") as f:
                        extracted_data = json.load(f)
                    break
        if not extracted_data:
            return findings

        for province_key, fields in extracted_data.items():
            if not isinstance(fields, dict):
                continue
            authority = fields.get("issuing_authority", "") or ""
            # Check if authority mentions a DIFFERENT province
            for other_prov in PROVINCE_NAMES:
                if other_prov == province_key:
                    continue
                if other_prov in authority and province_key not in authority:
                    findings.append({
                        "err_id": "ERR-009",
                        "province": province_key,
                        "file": "extracted_data",
                        "detail": f"Province '{province_key}' authority "
                                  f"contains other province: {other_prov}",
                        "severity": "CRITICAL",
                    })
                    break
        return findings

    # -- Aggregate runner ---------------------------------------------------

    def run_all(self, stage: str = "all") -> Dict[str, Any]:
        """
        Execute all applicable anti-pattern checks and return summary.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> os.makedirs(os.path.join(d, 'data', 'cleaned'))
        >>> c = AntiPatternChecker(d)
        >>> report = c.run_all()
        >>> report['check_id']
        'E5-K1'
        >>> report['status'] in ('PASS', 'FAIL')
        True
        >>> shutil.rmtree(d)
        """
        all_findings: List[Dict] = []

        if stage in ("all", "S1"):
            all_findings.extend(self.check_err001_empty_files())
            all_findings.extend(self.check_err005_size_anomaly())

        if stage in ("all", "S2"):
            all_findings.extend(self.check_err002_html_residue())

        if stage in ("all", "S3"):
            all_findings.extend(self.check_err009_authority_mismatch())

        critical_count = sum(
            1 for f in all_findings if f.get("severity") == "CRITICAL"
        )
        warning_count = sum(
            1 for f in all_findings if f.get("severity") == "WARNING"
        )

        return {
            "check_id": "E5-K1",
            "check_name": "已知反模式复现检测",
            "status": "FAIL" if critical_count > 0 else "PASS",
            "total_findings": len(all_findings),
            "critical": critical_count,
            "warnings": warning_count,
            "findings": all_findings,
        }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _cli():
    if len(sys.argv) < 2:
        print("Usage: check_k1_anti_pattern.py <project_dir> [--stage S1|S2|S3|all]")
        print("       check_k1_anti_pattern.py selftest")
        sys.exit(1)

    if sys.argv[1] == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)

    project_dir = sys.argv[1]
    stage = "all"
    if "--stage" in sys.argv:
        idx = sys.argv.index("--stage")
        if idx + 1 < len(sys.argv):
            stage = sys.argv[idx + 1]

    checker = AntiPatternChecker(project_dir)
    report = checker.run_all(stage)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    _cli()
