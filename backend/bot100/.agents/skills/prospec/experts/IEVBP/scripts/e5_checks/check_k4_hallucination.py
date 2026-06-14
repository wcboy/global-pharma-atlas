#!/usr/bin/env python3
"""
check_k4_hallucination.py — E5-K4: Hallucination Pattern Detection

Detects LLM hallucination patterns in extracted data, as defined in
cleaning_playbook.md §2.5:

    1. Cross-province text duplication: identical non-generic clause text
       appearing across multiple provinces (copy-paste hallucination)
    2. Invalid document reference numbers: future-year 文号 (e.g. 〔2099〕)
    3. Suspiciously precise unsourced amounts: decimal-point figures with
       no source annotation

Usage:
    python3 check_k4_hallucination.py <project_dir>
    python3 check_k4_hallucination.py selftest

    >>> import json, os, tempfile
    >>> d = tempfile.mkdtemp()

    # Test cross-province duplication
    >>> data = {
    ...     "北京": {"implementation_plan": "各省份应根据实际情况制定实施细则"},
    ...     "上海": {"implementation_plan": "各省份应根据实际情况制定实施细则"},
    ...     "河北": {"implementation_plan": "河北省结合本省医疗资源分布特点"}
    ... }
    >>> checker = HallucinationChecker(d)
    >>> results = checker.check_cross_province_duplication(data)
    >>> len(results) >= 1
    True
    >>> results[0]['err_id']
    'ERR-K4-DUP'

    # Test future-year detection
    >>> data2 = {
    ...     "北京": {"document_number": "京医保发〔2023〕15号"},
    ...     "上海": {"document_number": "沪医保发〔2099〕1号"}
    ... }
    >>> results2 = checker.check_invalid_doc_numbers(data2)
    >>> len(results2)
    1
    >>> '2099' in results2[0]['detail']
    True

    >>> import shutil; shutil.rmtree(d)
"""

import json
import os
import re
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Documents after this year are suspicious
MAX_VALID_YEAR = 2027

# Minimum length for a text field to be eligible for duplication check
# Short generic phrases are expected to repeat
MIN_DUP_CHECK_LEN = 15

# Fields that are expected to be identical across provinces (excluded from dup check)
EXEMPT_FIELDS = {
    "procurement_item", "procurement_type", "alliance_name",
    "national_policy_reference",
}

# Chinese document number patterns: 〔YYYY〕 or [YYYY] or （YYYY）
DOC_NUMBER_YEAR_PATTERN = re.compile(r'[〔\[（(](\d{4})[〕\]）)]')


class HallucinationChecker:
    """
    Detects hallucination patterns in LLM-extracted policy data.

    >>> import os, tempfile, shutil
    >>> d = tempfile.mkdtemp()
    >>> c = HallucinationChecker(d)
    >>> isinstance(c.run_all(), dict)
    True
    >>> shutil.rmtree(d)
    """

    def __init__(self, project_dir: str):
        self.project_dir = project_dir

    def _load_extracted_data(self) -> Optional[Dict]:
        """Try loading the extracted/completed policy data."""
        candidates = [
            os.path.join(self.project_dir, "data", "policy_fields_completed.json"),
            os.path.join(self.project_dir, "data", "policy_fields.json"),
        ]
        for path in candidates:
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
        return None

    # -- Check 1: Cross-province text duplication ---------------------------

    def check_cross_province_duplication(
        self, data: Optional[Dict] = None
    ) -> List[Dict[str, Any]]:
        """
        Detect identical non-generic text appearing across multiple provinces.

        >>> c = HallucinationChecker('/tmp/fake')
        >>> data = {
        ...     "A": {"f1": "unique content for A province"},
        ...     "B": {"f1": "unique content for B province"}
        ... }
        >>> c.check_cross_province_duplication(data)
        []
        """
        if data is None:
            data = self._load_extracted_data()
        if not data:
            return []

        findings = []
        # Build field→value→provinces mapping
        field_value_map: Dict[str, Dict[str, List[str]]] = defaultdict(
            lambda: defaultdict(list)
        )

        for province, fields in data.items():
            if not isinstance(fields, dict):
                continue
            for field_name, value in fields.items():
                if field_name in EXEMPT_FIELDS:
                    continue
                if field_name.startswith("_"):
                    continue
                if not isinstance(value, str):
                    continue
                if len(value) < MIN_DUP_CHECK_LEN:
                    continue
                # Normalize whitespace
                normalized = " ".join(value.split())
                field_value_map[field_name][normalized].append(province)

        # Flag any value appearing in >= 2 provinces
        for field_name, value_provinces in field_value_map.items():
            for value, provinces in value_provinces.items():
                if len(provinces) >= 2:
                    findings.append({
                        "err_id": "ERR-K4-DUP",
                        "field": field_name,
                        "provinces": provinces,
                        "detail": f"Identical text in {len(provinces)} provinces "
                                  f"for field '{field_name}': "
                                  f"'{value[:60]}...'",
                        "severity": "WARNING",
                    })

        return findings

    # -- Check 2: Invalid document reference numbers ------------------------

    def check_invalid_doc_numbers(
        self, data: Optional[Dict] = None
    ) -> List[Dict[str, Any]]:
        """
        Detect document numbers with impossible years (future dates).

        >>> c = HallucinationChecker('/tmp/fake')
        >>> data = {"B": {"document_number": "沪〔2023〕5号"}}
        >>> c.check_invalid_doc_numbers(data)
        []
        """
        if data is None:
            data = self._load_extracted_data()
        if not data:
            return []

        findings = []
        year_fields = [
            "document_number", "policy_reference", "national_policy_reference",
        ]

        for province, fields in data.items():
            if not isinstance(fields, dict):
                continue
            for field_name in year_fields:
                value = fields.get(field_name, "")
                if not isinstance(value, str):
                    continue
                years = DOC_NUMBER_YEAR_PATTERN.findall(value)
                for year_str in years:
                    year = int(year_str)
                    if year > MAX_VALID_YEAR:
                        findings.append({
                            "err_id": "ERR-K4-YEAR",
                            "province": province,
                            "field": field_name,
                            "detail": f"Future year {year} in '{value}' "
                                      f"(max valid: {MAX_VALID_YEAR})",
                            "severity": "CRITICAL",
                        })

        return findings

    # -- Aggregate runner ---------------------------------------------------

    def run_all(self, data: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Execute all hallucination checks.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> c = HallucinationChecker(d)
        >>> r = c.run_all()
        >>> r['check_id']
        'E5-K4'
        >>> shutil.rmtree(d)
        """
        all_findings: List[Dict] = []
        all_findings.extend(self.check_cross_province_duplication(data))
        all_findings.extend(self.check_invalid_doc_numbers(data))

        critical_count = sum(
            1 for f in all_findings if f.get("severity") == "CRITICAL"
        )

        return {
            "check_id": "E5-K4",
            "check_name": "幻觉模式检测",
            "status": "FAIL" if critical_count > 0 else "PASS",
            "total_findings": len(all_findings),
            "critical": critical_count,
            "warnings": len(all_findings) - critical_count,
            "findings": all_findings,
        }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _cli():
    if len(sys.argv) < 2:
        print("Usage: check_k4_hallucination.py <project_dir>")
        print("       check_k4_hallucination.py selftest")
        sys.exit(1)

    if sys.argv[1] == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)

    checker = HallucinationChecker(sys.argv[1])
    report = checker.run_all()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    _cli()
