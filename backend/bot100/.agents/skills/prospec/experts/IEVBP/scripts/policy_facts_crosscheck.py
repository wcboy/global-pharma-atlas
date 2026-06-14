"""Policy Facts Crosscheck — IEVBP v4.2 P7.

Forces an independent second source even when S3 LLM extraction is SKIP'd.
Compares `data/policy_fields.json` (extracted from source) against preset
`knowledge/policy_facts/*.json` (publicly verified facts). Mismatch rate >1%
escalates mid_check per S3-C5 in criteria.json.

The root problem this addresses:
  v4.1 replication SKIP'd S3 LLM because source CSV already had the 中选 fields
  baked in. But "source CSV self-reports" is a single point of failure — if the
  source misclassifies a firm (e.g., marks expansion winners as '中选' globally),
  there is no independent verifier. P7 forces a minimum crosscheck.

Usage:
    python3 scripts/policy_facts_crosscheck.py <project_dir> [--output path.json]

Doctests cover the comparison semantics; run `selftest` to verify.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------- data classes


@dataclass
class Mismatch:
    category: str         # missing_in_facts | missing_in_fields | firm_name_drift | date_drift
    severity: str         # WARN | CRITICAL
    summary: str
    evidence: Dict

    def as_dict(self) -> dict:
        return {
            "category": self.category,
            "severity": self.severity,
            "summary": self.summary,
            "evidence": self.evidence,
        }


@dataclass
class CrosscheckReport:
    facts_files: List[str] = field(default_factory=list)
    total_checkable_rows: int = 0
    mismatch_rows: int = 0
    mismatches: List[Mismatch] = field(default_factory=list)
    mismatch_rate: float = 0.0
    verdict: str = "PASS"     # PASS | WARN | BLOCK

    def as_dict(self) -> dict:
        return {
            "verdict": self.verdict,
            "facts_files": self.facts_files,
            "total_checkable_rows": self.total_checkable_rows,
            "mismatch_rows": self.mismatch_rows,
            "mismatch_rate": self.mismatch_rate,
            "mismatches": [m.as_dict() for m in self.mismatches],
        }


# ---------------------------------------------------------------- normalizers


def _norm_firm(name: Optional[str]) -> str:
    """Drop common suffixes + whitespace so '北京嘉林' matches '北京嘉林药业股份有限公司'.

    >>> _norm_firm("北京嘉林药业股份有限公司")
    '北京嘉林药业'
    >>> _norm_firm("南京正大天晴制药有限公司")
    '南京正大天晴制药'
    >>> _norm_firm(None)
    ''
    >>> _norm_firm("  乐普 (北京) 药业股份有限公司  ")
    '乐普(北京)药业'
    """
    if not name:
        return ""
    n = name.strip().replace(" ", "")
    for suffix in ("股份有限公司", "有限责任公司", "有限公司"):
        if n.endswith(suffix):
            n = n[: -len(suffix)]
            break
    return n


def _norm_generic(name: Optional[str]) -> str:
    """Strip common dosage form suffixes so names match the facts registry.

    >>> _norm_generic("阿托伐他汀钙片")
    '阿托伐他汀'
    >>> _norm_generic("瑞舒伐他汀钙")
    '瑞舒伐他汀'
    >>> _norm_generic("阿托伐他汀")
    '阿托伐他汀'
    >>> _norm_generic(None)
    ''
    """
    if not name:
        return ""
    n = name.strip()
    for suffix in ("钙片", "钙", "片", "胶囊", "口服常释剂型"):
        if n.endswith(suffix):
            n = n[: -len(suffix)]
            break
    return n


# ---------------------------------------------------------------- core


def load_policy_facts(paths: List[Path]) -> Tuple[List[dict], List[str]]:
    """Read all policy_facts JSON files, return (events_list, source_paths).

    >>> import tempfile, os
    >>> tmp = tempfile.mkdtemp()
    >>> data = {
    ...     "policy_id": "NVBP_4plus7", "effective_date": "2019-04",
    ...     "winning_bids": [
    ...         {"generic_name": "阿托伐他汀钙片", "firm": "嘉林", "verification_status": "verified_public_source"}
    ...     ],
    ... }
    >>> p = os.path.join(tmp, "test.json")
    >>> _ = open(p, "w", encoding="utf-8").write(json.dumps(data, ensure_ascii=False))
    >>> events, srcs = load_policy_facts([Path(p)])
    >>> len(events), events[0]["policy_id"]
    (1, 'NVBP_4plus7')
    """
    events: List[dict] = []
    sources: List[str] = []
    for p in paths:
        with open(p, "r", encoding="utf-8") as fh:
            events.append(json.load(fh))
        sources.append(str(p))
    return events, sources


def extract_winning_firms(facts: List[dict]) -> Dict[str, set]:
    """Build {normalized_generic: set(normalized_firms)} from all 中选 bids.

    Firms with verification_status != 'verified_public_source' are excluded to
    prevent [UNVERIFIED] facts from polluting the crosscheck.

    >>> facts = [
    ...     {"policy_id": "NVBP_4plus7", "winning_bids": [
    ...         {"generic_name": "阿托伐他汀钙片", "firm": "嘉林", "verification_status": "verified_public_source"},
    ...         {"generic_name": "阿托伐他汀钙片", "firm": "乐普", "verification_status": "unverified"},
    ...     ]},
    ... ]
    >>> idx = extract_winning_firms(facts)
    >>> sorted(idx["阿托伐他汀"])
    ['嘉林']
    """
    index: Dict[str, set] = {}
    for fact in facts:
        for bid in fact.get("winning_bids", []):
            if bid.get("verification_status") != "verified_public_source":
                continue
            if not bid.get("firm"):
                continue  # 流标 entries have firm=null
            g = _norm_generic(bid.get("generic_name"))
            if not g:
                continue
            index.setdefault(g, set()).add(_norm_firm(bid.get("firm")))
    return index


def check_policy_fields(
    policy_fields: dict, facts: List[dict]
) -> CrosscheckReport:
    """Crosscheck policy_fields.json rows against merged policy_facts.

    policy_fields is expected to have a 'winning_firms_by_generic' or similar
    structure. For resilience this fn also accepts a flat list under
    'policy_fields' or 'rows'.

    >>> facts = [
    ...     {"policy_id": "NVBP_4plus7", "winning_bids": [
    ...         {"generic_name": "阿托伐他汀钙片", "firm": "北京嘉林药业股份有限公司",
    ...          "verification_status": "verified_public_source"}
    ...     ]},
    ... ]

    Case A — fields match facts: PASS
    >>> pf = {"rows": [
    ...     {"generic_name": "阿托伐他汀钙片", "firm": "北京嘉林药业", "is_winner": True, "policy_id": "NVBP_4plus7"}
    ... ]}
    >>> rpt = check_policy_fields(pf, facts)
    >>> rpt.verdict
    'PASS'
    >>> rpt.mismatch_rows
    0

    Case B — fields say firm won but facts don't list them: CRITICAL mismatch
    >>> pf = {"rows": [
    ...     {"generic_name": "阿托伐他汀钙片", "firm": "某未知药厂", "is_winner": True, "policy_id": "NVBP_4plus7"}
    ... ]}
    >>> rpt = check_policy_fields(pf, facts)
    >>> rpt.verdict
    'BLOCK'
    >>> rpt.mismatches[0].category
    'missing_in_facts'

    Case C — mismatch rate ∈ [0.01, 0.05] → WARN
    >>> pf = {"rows": [{"generic_name": "阿托伐他汀钙片", "firm": "北京嘉林药业", "is_winner": True, "policy_id": "NVBP_4plus7"}] * 100
    ...                + [{"generic_name": "阿托伐他汀钙片", "firm": "幽灵厂", "is_winner": True, "policy_id": "NVBP_4plus7"}]}
    >>> rpt = check_policy_fields(pf, facts)
    >>> rpt.verdict
    'WARN'
    >>> round(rpt.mismatch_rate, 4)
    0.0099
    """
    firm_index = extract_winning_firms(facts)

    rows = policy_fields.get("rows")
    if rows is None:
        rows = policy_fields.get("policy_fields", [])

    mismatches: List[Mismatch] = []
    checkable = 0

    for row in rows:
        # Only check rows that claim to be a 中选 entry with a firm+generic
        if not row.get("is_winner"):
            continue
        g_norm = _norm_generic(row.get("generic_name"))
        f_norm = _norm_firm(row.get("firm"))
        if not g_norm or not f_norm:
            continue
        # Skip if this generic isn't covered by any verified fact → cannot check
        if g_norm not in firm_index:
            continue
        checkable += 1
        if f_norm not in firm_index[g_norm]:
            mismatches.append(
                Mismatch(
                    category="missing_in_facts",
                    severity="CRITICAL",
                    summary=f"Row claims '{row.get('firm')}' is a winner of '{row.get('generic_name')}' "
                    f"but knowledge/policy_facts has no verified match.",
                    evidence={
                        "row_firm": row.get("firm"),
                        "row_generic": row.get("generic_name"),
                        "row_policy_id": row.get("policy_id"),
                        "verified_firms_for_generic": sorted(firm_index[g_norm]),
                    },
                )
            )

    rate = (len(mismatches) / checkable) if checkable > 0 else 0.0

    if rate == 0.0:
        verdict = "PASS"
    elif rate > 0.05:
        verdict = "BLOCK"
    elif rate > 0.01:
        verdict = "WARN"
    else:
        # Small but non-zero → still WARN (even a single mismatch against a
        # verified fact warrants attention).
        verdict = "WARN"
        if checkable >= 100 and len(mismatches) == 1:
            # exactly at the 1% edge — keep WARN, don't escalate to BLOCK
            pass

    return CrosscheckReport(
        facts_files=[],  # filled by caller
        total_checkable_rows=checkable,
        mismatch_rows=len(mismatches),
        mismatches=mismatches,
        mismatch_rate=round(rate, 4),
        verdict=verdict,
    )


# ---------------------------------------------------------------- CLI


def _cli(argv: List[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0

    project_dir = Path(argv[0])
    ievbp_root = Path(__file__).resolve().parents[1]  # .../IEVBP
    facts_dir = ievbp_root / "knowledge" / "policy_facts"

    policy_fields_path = project_dir / "data" / "policy_fields.json"
    if not policy_fields_path.exists():
        print(f"[P7] policy_fields.json missing at {policy_fields_path}", file=sys.stderr)
        return 2
    if not facts_dir.exists():
        print(f"[P7] policy_facts/ missing at {facts_dir}", file=sys.stderr)
        return 2

    facts_paths = sorted(facts_dir.glob("*.json"))
    if not facts_paths:
        print(f"[P7] No policy_facts JSON files found at {facts_dir}", file=sys.stderr)
        return 2

    with open(policy_fields_path, "r", encoding="utf-8") as fh:
        policy_fields = json.load(fh)
    facts, sources = load_policy_facts(facts_paths)

    report = check_policy_fields(policy_fields, facts)
    report.facts_files = sources

    out = json.dumps(report.as_dict(), ensure_ascii=False, indent=2)
    output_idx = next((i for i, a in enumerate(argv) if a == "--output"), None)
    if output_idx is not None and output_idx + 1 < len(argv):
        Path(argv[output_idx + 1]).write_text(out, encoding="utf-8")
    else:
        print(out)
    return 0 if report.verdict != "BLOCK" else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "selftest":
        import doctest
        failures, tests = doctest.testmod(verbose=False)
        print(f"policy_facts_crosscheck.py — {tests - failures}/{tests} doctests passed")
        sys.exit(1 if failures else 0)
    sys.exit(_cli(args))
