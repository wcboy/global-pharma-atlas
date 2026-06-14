#!/usr/bin/env python3
"""
check_m4_guaranteed_sampling.py — E5-M4: Guaranteed Sampling Coverage

Verifies that the pipeline's search/completion stage covers all 31 provinces
plus Xinjiang Corps. Checks for missing province slots in the output.

Usage:
    python3 check_m4_guaranteed_sampling.py <project_dir> [--strict]
    python3 check_m4_guaranteed_sampling.py selftest

    >>> checker = GuaranteedSamplingChecker('/tmp/f')
    >>> FULL = checker.FULL_PROVINCE_SET
    >>> len(FULL)
    32

    >>> data = {p: {"policy_name": "test"} for p in FULL}
    >>> r = checker.check(data)
    >>> r['status']
    'PASS'
    >>> r['coverage_pct']
    100.0

    >>> partial = {p: {"policy_name": "t"} for p in list(FULL)[:20]}
    >>> r2 = checker.check(partial)
    >>> r2['status']
    'FAIL'
    >>> r2['missing_count']
    12

    >>> r3 = checker.check({})
    >>> r3['status']
    'FAIL'
    >>> r3['missing_count']
    32
"""

import json
import os
import sys
from typing import Any, Dict, Optional, Set


class GuaranteedSamplingChecker:
    """
    E5-M4: Province coverage guarantee.

    >>> c = GuaranteedSamplingChecker('/tmp/f')
    >>> c.FULL_PROVINCE_SET == c.FULL_PROVINCE_SET
    True
    """

    FULL_PROVINCE_SET: Set[str] = {
        "北京", "天津", "河北", "山西", "内蒙古",
        "辽宁", "吉林", "黑龙江",
        "上海", "江苏", "浙江", "安徽", "福建", "江西", "山东",
        "河南", "湖北", "湖南",
        "广东", "广西", "海南",
        "重庆", "四川", "贵州", "云南", "西藏",
        "陕西", "甘肃", "青海", "宁夏", "新疆",
        "新疆兵团",
    }

    COVERAGE_WARN_THRESHOLD = 0.9   # <90% → WARNING
    COVERAGE_FAIL_THRESHOLD = 0.7   # <70% → CRITICAL

    def __init__(self, project_dir: str):
        self.project_dir = project_dir

    def _load_data(self) -> Optional[Dict]:
        for candidate in [
            os.path.join(self.project_dir, "data", "policy_fields_completed.json"),
            os.path.join(self.project_dir, "data", "policy_fields.json"),
        ]:
            if os.path.isfile(candidate):
                with open(candidate, "r", encoding="utf-8") as f:
                    return json.load(f)
        return None

    def check(
        self, data: Optional[Dict] = None, strict: bool = False
    ) -> Dict[str, Any]:
        """
        Check province coverage.

        In strict mode, non-empty field content is also required.

        >>> c = GuaranteedSamplingChecker('/tmp/f')
        >>> c.check({"北京": {"x": 1}})['missing_count']
        31
        """
        if data is None:
            data = self._load_data()
        if data is None:
            data = {}

        present_provinces = {
            k for k in data.keys()
            if isinstance(data.get(k), dict) and not k.startswith("_")
        }

        missing = self.FULL_PROVINCE_SET - present_provinces
        coverage = len(present_provinces & self.FULL_PROVINCE_SET)
        total = len(self.FULL_PROVINCE_SET)
        pct = round(coverage / total * 100, 1) if total > 0 else 0.0

        # Strict mode: check for completely empty entries
        empty_entries = []
        if strict:
            for prov in present_provinces & self.FULL_PROVINCE_SET:
                fields = data[prov]
                non_empty = sum(
                    1 for v in fields.values() if v and str(v).strip()
                )
                if non_empty == 0:
                    empty_entries.append(prov)

        findings = []
        if missing:
            findings.append({
                "err_id": "E5-M4",
                "detail": f"Missing {len(missing)} province(s): "
                          f"{', '.join(sorted(missing))}",
                "severity": "CRITICAL" if pct < 70 else "WARNING",
            })
        for ep in empty_entries:
            findings.append({
                "err_id": "E5-M4",
                "province": ep,
                "detail": f"{ep}: all fields are empty",
                "severity": "WARNING",
            })

        return {
            "check_id": "E5-M4",
            "check_name": "Province 覆盖率保证",
            "status": "FAIL" if missing else "PASS",
            "coverage_pct": pct,
            "coverage_count": coverage,
            "total_expected": total,
            "missing_count": len(missing),
            "missing_provinces": sorted(missing),
            "empty_entries": sorted(empty_entries),
            "total_findings": len(findings),
            "critical": sum(1 for f in findings if f["severity"] == "CRITICAL"),
            "warnings": sum(1 for f in findings if f["severity"] == "WARNING"),
            "findings": findings,
        }

    def run_all(self, strict: bool = False) -> Dict[str, Any]:
        """Alias for check()."""
        return self.check(strict=strict)


def _cli():
    if len(sys.argv) < 2:
        print("Usage: check_m4_guaranteed_sampling.py <project_dir> [--strict]")
        print("       check_m4_guaranteed_sampling.py selftest")
        sys.exit(1)
    if sys.argv[1] == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)
    strict = "--strict" in sys.argv
    checker = GuaranteedSamplingChecker(sys.argv[1])
    report = checker.run_all(strict=strict)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    _cli()
