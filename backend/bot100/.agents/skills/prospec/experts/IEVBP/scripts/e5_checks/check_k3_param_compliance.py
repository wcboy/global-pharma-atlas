#!/usr/bin/env python3
"""
check_k3_param_compliance.py — E5-K3: Parameter Compliance Check

Validates that critical pipeline parameters comply with recommended values
from cleaning_playbook.md and criteria.json.

Key Parameters Checked:
    - content_truncation_chars: >= 20000  (ref: F010/LRN-008)
    - llm_max_tokens:           >= 4096   (ref: F010)
    - llm_temperature:          <= 0.1    (ref: LRN-009)
    - prompt_placeholder:       uses __PLACEHOLDER__, not {} (ref: F006/LRN-007)

Usage:
    python3 check_k3_param_compliance.py <project_dir>
    python3 check_k3_param_compliance.py selftest

    >>> import json, os, tempfile
    >>> d = tempfile.mkdtemp()
    >>> # Good config
    >>> cfg = {
    ...     "llm_config": {
    ...         "temperature": 0.05,
    ...         "max_tokens": 8192
    ...     },
    ...     "scraping_config": {
    ...         "content_truncation_chars": 25000
    ...     }
    ... }
    >>> with open(os.path.join(d, 'project_config.json'), 'w') as f:
    ...     json.dump(cfg, f)
    >>> checker = ParamComplianceChecker(d)
    >>> report = checker.run_all()
    >>> report['status']
    'PASS'

    >>> # Bad config — temperature too high
    >>> cfg['llm_config']['temperature'] = 0.7
    >>> cfg['llm_config']['max_tokens'] = 2048
    >>> with open(os.path.join(d, 'project_config.json'), 'w') as f:
    ...     json.dump(cfg, f)
    >>> checker2 = ParamComplianceChecker(d)
    >>> report2 = checker2.run_all()
    >>> report2['status']
    'FAIL'
    >>> len(report2['findings']) >= 2
    True

    >>> import shutil; shutil.rmtree(d)
"""

import json
import os
import re
import sys
from typing import Any, Dict, List


# ---------------------------------------------------------------------------
# Recommended parameter bounds (from criteria.json E5-K3)
# ---------------------------------------------------------------------------

PARAM_RULES = {
    "content_truncation_chars": {
        "min": 20000,
        "path": ["scraping_config", "content_truncation_chars"],
        "reference": "F010/LRN-008",
    },
    "llm_max_tokens": {
        "min": 4096,
        "path": ["llm_config", "max_tokens"],
        "reference": "F010",
    },
    "llm_temperature": {
        "max": 0.1,
        "path": ["llm_config", "temperature"],
        "reference": "LRN-009",
    },
}


class ParamComplianceChecker:
    """
    Validates project config parameters against compliance rules.

    >>> import os, tempfile, shutil, json
    >>> d = tempfile.mkdtemp()
    >>> with open(os.path.join(d, 'project_config.json'), 'w') as f:
    ...     json.dump({"llm_config": {"temperature": 0.0, "max_tokens": 4096},
    ...                "scraping_config": {"content_truncation_chars": 20000}}, f)
    >>> c = ParamComplianceChecker(d)
    >>> c.run_all()['status']
    'PASS'
    >>> shutil.rmtree(d)
    """

    def __init__(self, project_dir: str):
        self.project_dir = project_dir
        self.config = self._load_config()

    def _load_config(self) -> Dict[str, Any]:
        """
        Load project_config.json — search in project dir and standard locations.
        """
        candidates = [
            os.path.join(self.project_dir, "project_config.json"),
            os.path.join(
                self.project_dir, "..", "..", "projects",
                "ievbp-dental-implant", "project_config.json"
            ),
        ]
        for path in candidates:
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
        return {}

    def _resolve_path(self, data: Dict, path: List[str]) -> Any:
        """
        Traverse nested dict by key path.

        >>> c = ParamComplianceChecker('/tmp/fake')
        >>> c._resolve_path({'a': {'b': 42}}, ['a', 'b'])
        42
        >>> c._resolve_path({'a': 1}, ['a', 'b']) is None
        True
        """
        current = data
        for key in path:
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                return None
        return current

    def check_numeric_params(self) -> List[Dict[str, Any]]:
        """
        Check numeric parameters against min/max bounds.

        >>> import os, tempfile, json, shutil
        >>> d = tempfile.mkdtemp()
        >>> with open(os.path.join(d, 'project_config.json'), 'w') as f:
        ...     json.dump({"llm_config": {"temperature": 0.5, "max_tokens": 1024},
        ...                "scraping_config": {"content_truncation_chars": 5000}}, f)
        >>> c = ParamComplianceChecker(d)
        >>> findings = c.check_numeric_params()
        >>> len(findings)
        3
        >>> shutil.rmtree(d)
        """
        findings = []
        if not self.config:
            findings.append({
                "err_id": "E5-K3",
                "param": "project_config.json",
                "detail": "Config file not found or empty",
                "severity": "WARNING",
            })
            return findings

        for param_name, rule in PARAM_RULES.items():
            value = self._resolve_path(self.config, rule["path"])
            if value is None:
                findings.append({
                    "err_id": "E5-K3",
                    "param": param_name,
                    "detail": f"Parameter not found at path {rule['path']}",
                    "severity": "WARNING",
                    "reference": rule["reference"],
                })
                continue

            if "min" in rule and value < rule["min"]:
                findings.append({
                    "err_id": "E5-K3",
                    "param": param_name,
                    "detail": f"Value {value} < minimum {rule['min']}",
                    "severity": "CRITICAL",
                    "reference": rule["reference"],
                })

            if "max" in rule and value > rule["max"]:
                findings.append({
                    "err_id": "E5-K3",
                    "param": param_name,
                    "detail": f"Value {value} > maximum {rule['max']}",
                    "severity": "CRITICAL",
                    "reference": rule["reference"],
                })

        return findings

    def check_placeholder_usage(self) -> List[Dict[str, Any]]:
        """
        ERR-003/ERR-014: Check that Python scripts use __PLACEHOLDER__ not {}.

        Scans .py files in the scripts directory for dangerous .format() usage
        on strings that contain JSON-like braces.

        >>> import os, tempfile, shutil
        >>> d = tempfile.mkdtemp()
        >>> sd = os.path.join(d, 'scripts')
        >>> os.makedirs(sd)
        >>> with open(os.path.join(sd, 'safe.py'), 'w') as f:
        ...     _ = f.write('prompt = "extract __FIELD__".replace("__FIELD__", x)')
        >>> c = ParamComplianceChecker(d)
        >>> c.check_placeholder_usage()
        []
        >>> shutil.rmtree(d)
        """
        findings = []
        scripts_dir = os.path.join(self.project_dir, "scripts")
        if not os.path.isdir(scripts_dir):
            return findings

        # Pattern: .format() called and file also contains {"
        dangerous_pattern = re.compile(r'\.format\s*\(')

        for fname in sorted(os.listdir(scripts_dir)):
            if not fname.endswith(".py"):
                continue
            fpath = os.path.join(scripts_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    content = f.read()
                # Skip if no .format() calls
                if not dangerous_pattern.search(content):
                    continue
                # Check if same file has JSON braces in string literals
                if '{"' in content or "'{" in content:
                    findings.append({
                        "err_id": "E5-K3",
                        "param": "prompt_placeholder",
                        "file": fpath,
                        "detail": f"File uses .format() with JSON braces — "
                                  f"risk of ERR-003 (KeyError). "
                                  f"Use __PLACEHOLDER__ + .replace() instead.",
                        "severity": "WARNING",
                        "reference": "F006/LRN-007",
                    })
            except OSError:
                pass

        return findings

    def run_all(self) -> Dict[str, Any]:
        """
        Run all parameter compliance checks.

        >>> import os, tempfile, json, shutil
        >>> d = tempfile.mkdtemp()
        >>> with open(os.path.join(d, 'project_config.json'), 'w') as f:
        ...     json.dump({"llm_config": {"temperature": 0.0, "max_tokens": 8192},
        ...                "scraping_config": {"content_truncation_chars": 25000}}, f)
        >>> c = ParamComplianceChecker(d)
        >>> r = c.run_all()
        >>> r['check_id']
        'E5-K3'
        >>> r['status']
        'PASS'
        >>> shutil.rmtree(d)
        """
        all_findings: List[Dict] = []
        all_findings.extend(self.check_numeric_params())
        all_findings.extend(self.check_placeholder_usage())

        critical_count = sum(
            1 for f in all_findings if f.get("severity") == "CRITICAL"
        )

        return {
            "check_id": "E5-K3",
            "check_name": "参数合规性",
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
        print("Usage: check_k3_param_compliance.py <project_dir>")
        print("       check_k3_param_compliance.py selftest")
        sys.exit(1)

    if sys.argv[1] == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)

    checker = ParamComplianceChecker(sys.argv[1])
    report = checker.run_all()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    _cli()
