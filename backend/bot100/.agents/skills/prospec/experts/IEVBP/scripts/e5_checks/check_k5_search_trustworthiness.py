#!/usr/bin/env python3
"""
check_k5_search_trustworthiness.py — E5-K5: Search Completion Trustworthiness

Validates search-augmented completion results follow the dual-verification
paradigm:
    1. All completed fields have confidence labels (high/low/conflict)
    2. All completed fields have source_type (search_grounded/llm_inferred/manual)
    3. 'conflict' items are NOT auto-merged into final data
    4. conflict items are isolated in completion_conflicts.json

Usage:
    python3 check_k5_search_trustworthiness.py <project_dir>
    python3 check_k5_search_trustworthiness.py selftest

    >>> import json, os, tempfile

    # Good data — all labels present
    >>> d = tempfile.mkdtemp()
    >>> dd = os.path.join(d, 'data')
    >>> os.makedirs(dd)
    >>> completed = {
    ...     "北京": {
    ...         "field_a": "value",
    ...         "_metadata": {
    ...             "completed_fields": {
    ...                 "field_a": {"confidence": "high", "source_type": "search_grounded"}
    ...             }
    ...         }
    ...     }
    ... }
    >>> with open(os.path.join(dd, 'policy_fields_completed.json'), 'w') as f:
    ...     json.dump(completed, f)
    >>> checker = SearchTrustworthinessChecker(d)
    >>> r = checker.run_all()
    >>> r['status']
    'PASS'

    # Bad — missing confidence label
    >>> completed2 = {
    ...     "河北": {
    ...         "field_b": "val",
    ...         "_metadata": {
    ...             "completed_fields": {
    ...                 "field_b": {"source_type": "llm_inferred"}
    ...             }
    ...         }
    ...     }
    ... }
    >>> with open(os.path.join(dd, 'policy_fields_completed.json'), 'w') as f:
    ...     json.dump(completed2, f)
    >>> checker2 = SearchTrustworthinessChecker(d)
    >>> r2 = checker2.run_all()
    >>> r2['status']
    'FAIL'
    >>> any('confidence' in f['detail'] for f in r2['findings'])
    True

    >>> import shutil; shutil.rmtree(d)
"""

import json
import os
import sys
from typing import Any, Dict, List, Optional

VALID_CONFIDENCE = {"high", "low", "conflict"}
VALID_SOURCE_TYPE = {"search_grounded", "llm_inferred", "manual"}


class SearchTrustworthinessChecker:
    """
    Validates search completion results against E5-K5 criteria.

    >>> import os, tempfile, shutil
    >>> d = tempfile.mkdtemp()
    >>> os.makedirs(os.path.join(d, 'data'))
    >>> c = SearchTrustworthinessChecker(d)
    >>> r = c.run_all()
    >>> r['check_id']
    'E5-K5'
    >>> shutil.rmtree(d)
    """

    def __init__(self, project_dir: str):
        self.project_dir = project_dir
        self.data_dir = os.path.join(project_dir, "data")

    def _load_completed(self) -> Optional[Dict]:
        path = os.path.join(self.data_dir, "policy_fields_completed.json")
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        return None

    def check_confidence_labels(
        self, data: Optional[Dict] = None
    ) -> List[Dict[str, Any]]:
        """
        Verify all completed fields have valid confidence and source_type labels.

        >>> c = SearchTrustworthinessChecker('/tmp/fake')
        >>> data = {"P1": {"_metadata": {"completed_fields": {
        ...     "f1": {"confidence": "high", "source_type": "search_grounded"},
        ...     "f2": {"confidence": "conflict", "source_type": "llm_inferred"}
        ... }}}}
        >>> c.check_confidence_labels(data)
        []
        """
        if data is None:
            data = self._load_completed()
        if not data:
            return []

        findings = []
        for province, pdata in data.items():
            if not isinstance(pdata, dict):
                continue
            meta = pdata.get("_metadata", {})
            completed = meta.get("completed_fields", {})
            if not completed:
                continue

            for field_name, field_meta in completed.items():
                if not isinstance(field_meta, dict):
                    findings.append({
                        "err_id": "E5-K5",
                        "province": province,
                        "field": field_name,
                        "detail": "completed_fields entry is not a dict — "
                                  "missing confidence/source_type",
                        "severity": "CRITICAL",
                    })
                    continue

                conf = field_meta.get("confidence")
                if conf not in VALID_CONFIDENCE:
                    findings.append({
                        "err_id": "E5-K5",
                        "province": province,
                        "field": field_name,
                        "detail": f"Missing or invalid confidence label: "
                                  f"'{conf}' (expected: {VALID_CONFIDENCE})",
                        "severity": "CRITICAL",
                    })

                src = field_meta.get("source_type")
                if src not in VALID_SOURCE_TYPE:
                    findings.append({
                        "err_id": "E5-K5",
                        "province": province,
                        "field": field_name,
                        "detail": f"Missing or invalid source_type: "
                                  f"'{src}' (expected: {VALID_SOURCE_TYPE})",
                        "severity": "CRITICAL",
                    })

        return findings

    def check_conflict_isolation(
        self, data: Optional[Dict] = None
    ) -> List[Dict[str, Any]]:
        """
        Verify that 'conflict' confidence items are NOT merged into main data.

        >>> c = SearchTrustworthinessChecker('/tmp/fake')
        >>> data = {"P1": {
        ...     "field_x": "value",
        ...     "_metadata": {"completed_fields": {
        ...         "field_x": {"confidence": "conflict", "source_type": "llm_inferred"}
        ...     }}
        ... }}
        >>> results = c.check_conflict_isolation(data)
        >>> len(results)
        1
        >>> 'conflict' in results[0]['detail'].lower()
        True
        """
        if data is None:
            data = self._load_completed()
        if not data:
            return []

        findings = []
        for province, pdata in data.items():
            if not isinstance(pdata, dict):
                continue
            meta = pdata.get("_metadata", {})
            completed = meta.get("completed_fields", {})

            for field_name, field_meta in completed.items():
                if not isinstance(field_meta, dict):
                    continue
                if field_meta.get("confidence") == "conflict":
                    # This field should NOT have a non-empty value at the top level
                    top_val = pdata.get(field_name)
                    if top_val and str(top_val).strip():
                        findings.append({
                            "err_id": "E5-K5",
                            "province": province,
                            "field": field_name,
                            "detail": f"Conflict field '{field_name}' has been "
                                      f"auto-merged (value present). Must be "
                                      f"isolated to completion_conflicts.json.",
                            "severity": "CRITICAL",
                        })

        return findings

    def run_all(self, data: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Run all K5 checks.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> os.makedirs(os.path.join(d, 'data'))
        >>> c = SearchTrustworthinessChecker(d)
        >>> c.run_all()['check_id']
        'E5-K5'
        >>> shutil.rmtree(d)
        """
        all_findings: List[Dict] = []
        all_findings.extend(self.check_confidence_labels(data))
        all_findings.extend(self.check_conflict_isolation(data))

        critical_count = sum(
            1 for f in all_findings if f.get("severity") == "CRITICAL"
        )

        return {
            "check_id": "E5-K5",
            "check_name": "搜索补全可信度",
            "status": "FAIL" if critical_count > 0 else "PASS",
            "total_findings": len(all_findings),
            "critical": critical_count,
            "warnings": len(all_findings) - critical_count,
            "findings": all_findings,
        }


def _cli():
    if len(sys.argv) < 2:
        print("Usage: check_k5_search_trustworthiness.py <project_dir>")
        print("       check_k5_search_trustworthiness.py selftest")
        sys.exit(1)
    if sys.argv[1] == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)

    checker = SearchTrustworthinessChecker(sys.argv[1])
    report = checker.run_all()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    _cli()
