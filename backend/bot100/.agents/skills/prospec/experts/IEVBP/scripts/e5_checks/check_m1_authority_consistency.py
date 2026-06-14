#!/usr/bin/env python3
"""
check_m1_authority_consistency.py — E5-M1: Province-Authority Consistency

Spot-checks that issuing_authority contains the correct province name.
Randomly samples 2-3 provinces (or checks all if specified).

Usage:
    python3 check_m1_authority_consistency.py <project_dir> [--all]
    python3 check_m1_authority_consistency.py selftest

    >>> checker = AuthorityConsistencyChecker('/tmp/fake')
    >>> data = {
    ...     "北京": {"issuing_authority": "北京市医疗保障局"},
    ...     "上海": {"issuing_authority": "上海市医疗保障局"},
    ...     "河北": {"issuing_authority": "河北省医疗保障局"},
    ... }
    >>> results = checker.check(data, sample_all=True)
    >>> results['status']
    'PASS'
    >>> results['checked_count']
    3

    >>> data2 = {
    ...     "北京": {"issuing_authority": "北京市医保局"},
    ...     "河北": {"issuing_authority": "山东省医疗保障局"},
    ... }
    >>> r2 = checker.check(data2, sample_all=True)
    >>> r2['status']
    'FAIL'
    >>> r2['findings'][0]['province']
    '河北'
"""

import json
import os
import random
import sys
from typing import Any, Dict, List, Optional


# Province name → expected authority substrings
# Some provinces have alternative names in authority titles
PROVINCE_AUTHORITY_MAP = {
    "北京": ["北京"],
    "天津": ["天津"],
    "河北": ["河北"],
    "山西": ["山西"],
    "内蒙古": ["内蒙古"],
    "辽宁": ["辽宁"],
    "吉林": ["吉林"],
    "黑龙江": ["黑龙江"],
    "上海": ["上海"],
    "江苏": ["江苏"],
    "浙江": ["浙江"],
    "安徽": ["安徽"],
    "福建": ["福建"],
    "江西": ["江西"],
    "山东": ["山东"],
    "河南": ["河南"],
    "湖北": ["湖北"],
    "湖南": ["湖南"],
    "广东": ["广东"],
    "广西": ["广西"],
    "海南": ["海南"],
    "重庆": ["重庆"],
    "四川": ["四川"],
    "贵州": ["贵州"],
    "云南": ["云南"],
    "西藏": ["西藏"],
    "陕西": ["陕西"],
    "甘肃": ["甘肃"],
    "青海": ["青海"],
    "宁夏": ["宁夏"],
    "新疆": ["新疆"],
    "新疆兵团": ["新疆", "兵团"],
}

DEFAULT_SAMPLE_SIZE = 3


class AuthorityConsistencyChecker:
    """
    E5-M1: Province↔Authority string consistency check.

    >>> c = AuthorityConsistencyChecker('/tmp/fake')
    >>> isinstance(c.run_all(), dict)
    True
    """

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
        self, data: Optional[Dict] = None, sample_all: bool = False
    ) -> Dict[str, Any]:
        """
        Check province-authority consistency for sampled or all provinces.

        >>> c = AuthorityConsistencyChecker('/tmp/f')
        >>> c.check({}, sample_all=True)['status']
        'PASS'
        """
        if data is None:
            data = self._load_data()
        if not data:
            return {
                "check_id": "E5-M1",
                "check_name": "Province-Authority 一致性",
                "status": "PASS",
                "checked_count": 0,
                "findings": [],
                "note": "No data file found",
            }

        # Select provinces to check
        provinces = [
            k for k in data.keys()
            if isinstance(data[k], dict) and not k.startswith("_")
        ]
        if not sample_all and len(provinces) > DEFAULT_SAMPLE_SIZE:
            provinces = random.sample(provinces, DEFAULT_SAMPLE_SIZE)

        findings = []
        for prov in provinces:
            fields = data[prov]
            authority = fields.get("issuing_authority", "") or ""
            if not authority:
                continue

            expected_substrings = PROVINCE_AUTHORITY_MAP.get(prov, [prov])
            if not any(sub in authority for sub in expected_substrings):
                findings.append({
                    "err_id": "E5-M1",
                    "province": prov,
                    "authority": authority,
                    "detail": f"Authority '{authority}' does not contain "
                              f"expected province markers: {expected_substrings}",
                    "severity": "CRITICAL",
                })

        return {
            "check_id": "E5-M1",
            "check_name": "Province-Authority 一致性",
            "status": "FAIL" if findings else "PASS",
            "checked_count": len(provinces),
            "total_findings": len(findings),
            "critical": len(findings),
            "warnings": 0,
            "findings": findings,
        }

    def run_all(self, sample_all: bool = False) -> Dict[str, Any]:
        """Alias for check() with default data loading."""
        return self.check(sample_all=sample_all)


def _cli():
    if len(sys.argv) < 2:
        print("Usage: check_m1_authority_consistency.py <project_dir> [--all]")
        print("       check_m1_authority_consistency.py selftest")
        sys.exit(1)
    if sys.argv[1] == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)
    sample_all = "--all" in sys.argv
    checker = AuthorityConsistencyChecker(sys.argv[1])
    report = checker.run_all(sample_all=sample_all)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    _cli()
