#!/usr/bin/env python3
"""
checklist_manager.py — E5-exclusive Checklist Controller for IEVBP Pipeline

This script enforces a hard constraint: ONLY E5 Supervisor may tick checklist
items. E1-E4 (the executing experts) are forbidden from marking their own
work as complete. This implements the "separation of execution and verification"
principle that prevents sycophantic self-approval.

Architecture:
    checklists/checklist_{stage_id}.json  ←→  ChecklistManager
         ↑ read by E1-E4 (get_progress)          ↑ write by E5 only (tick)
         └── status: pending → done               └── assert_caller_is_e5()

Usage (E5 context only):
    >>> import json, os, tempfile
    >>> d = tempfile.mkdtemp()
    >>> cl_dir = os.path.join(d, 'checklists')
    >>> os.makedirs(cl_dir)
    >>> sample = {
    ...     "stage_id": "S0_SCOPE_CONFIRMATION",
    ...     "council_owner": "E1",
    ...     "description": "test",
    ...     "steps": [
    ...         {"id": "S0.1", "action": "step one", "verified_by": "E5", "status": "pending", "evidence": None},
    ...         {"id": "S0.2", "action": "step two", "verified_by": "E5", "status": "pending", "evidence": None}
    ...     ]
    ... }
    >>> with open(os.path.join(cl_dir, 'checklist_S0.json'), 'w') as f:
    ...     json.dump(sample, f)
    >>> mgr = ChecklistManager(cl_dir)

    # E5 can tick items
    >>> result = mgr.tick("S0", "S0.1", evidence="scope_report.md exists", caller="E5")
    >>> result['success']
    True
    >>> result['step']['status']
    'done'

    # E1-E4 are blocked
    >>> result = mgr.tick("S0", "S0.2", evidence="I did it", caller="E2")
    >>> result['success']
    False
    >>> 'NOT E5' in result['error']
    True

    # Progress query (anyone can read)
    >>> prog = mgr.get_progress("S0")
    >>> prog['total']
    2
    >>> prog['done']
    1
    >>> prog['pending']
    1
    >>> prog['completion_pct']
    50.0

    # List all stages
    >>> stages = mgr.list_stages()
    >>> 'S0' in [s['stage_id_short'] for s in stages]
    True

    # Reset a step (E5 only, for re-verification)
    >>> result = mgr.reset("S0", "S0.1", reason="evidence insufficient", caller="E5")
    >>> result['success']
    True
    >>> mgr.get_progress("S0")['done']
    0

    # Reset blocked for non-E5
    >>> result = mgr.reset("S0", "S0.1", reason="want to redo", caller="E1")
    >>> result['success']
    False

    # Cleanup
    >>> import shutil; shutil.rmtree(d)
"""

import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional


# ---------------------------------------------------------------------------
# Caller verification
# ---------------------------------------------------------------------------

ALLOWED_CALLERS = {"E5", "e5", "E5_supervisor", "supervisor"}


def assert_caller_is_e5(caller: str) -> None:
    """
    Hard gate: reject any caller that is not E5 Supervisor.

    This is the enforcement mechanism that prevents E1-E4 from self-approving
    their own checklist items. The caller identity is passed as a string
    parameter by the orchestrator — in a real deployment, this would be
    backed by cryptographic signing or process-level isolation.

    >>> assert_caller_is_e5("E5")  # passes silently
    >>> assert_caller_is_e5("E5_supervisor")  # passes silently
    >>> assert_caller_is_e5("E2")
    Traceback (most recent call last):
    PermissionError: CHECKLIST VIOLATION: Caller 'E2' is NOT E5. Only E5 Supervisor may modify checklists. E1-E4 are forbidden from marking their own work as complete.
    >>> assert_caller_is_e5("E1")
    Traceback (most recent call last):
    PermissionError: CHECKLIST VIOLATION: Caller 'E1' is NOT E5. Only E5 Supervisor may modify checklists. E1-E4 are forbidden from marking their own work as complete.
    >>> assert_caller_is_e5("E3")
    Traceback (most recent call last):
    PermissionError: CHECKLIST VIOLATION: Caller 'E3' is NOT E5. Only E5 Supervisor may modify checklists. E1-E4 are forbidden from marking their own work as complete.
    >>> assert_caller_is_e5("E4")
    Traceback (most recent call last):
    PermissionError: CHECKLIST VIOLATION: Caller 'E4' is NOT E5. Only E5 Supervisor may modify checklists. E1-E4 are forbidden from marking their own work as complete.
    """
    if caller not in ALLOWED_CALLERS:
        raise PermissionError(
            f"CHECKLIST VIOLATION: Caller '{caller}' is NOT E5. "
            "Only E5 Supervisor may modify checklists. "
            "E1-E4 are forbidden from marking their own work as complete."
        )


# ---------------------------------------------------------------------------
# ChecklistManager
# ---------------------------------------------------------------------------

class ChecklistManager:
    """
    Manages stage checklists for the IEVBP pipeline.

    Reads/writes checklist_{stage_id}.json files in a designated directory.
    Write operations (tick, reset) enforce E5-only access via assert_caller_is_e5().

    >>> import json, os, tempfile
    >>> d = tempfile.mkdtemp()
    >>> cl_dir = os.path.join(d, 'checklists')
    >>> os.makedirs(cl_dir)
    >>> sample = {
    ...     "stage_id": "S1_SCRAPING",
    ...     "council_owner": "E2",
    ...     "description": "test",
    ...     "steps": [
    ...         {"id": "S1.1", "action": "a", "verified_by": "E5", "status": "pending", "evidence": None},
    ...         {"id": "S1.2", "action": "b", "verified_by": "E5", "status": "pending", "evidence": None},
    ...         {"id": "S1.3", "action": "c", "verified_by": "E5", "status": "pending", "evidence": None}
    ...     ]
    ... }
    >>> with open(os.path.join(cl_dir, 'checklist_S1.json'), 'w') as f:
    ...     json.dump(sample, f)
    >>> mgr = ChecklistManager(cl_dir)
    >>> mgr.tick("S1", "S1.1", "url found", caller="E5")['success']
    True
    >>> mgr.tick("S1", "S1.2", "cleaned", caller="E5")['success']
    True
    >>> prog = mgr.get_progress("S1")
    >>> prog['done']
    2
    >>> prog['pending']
    1
    >>> round(prog['completion_pct'], 1)
    66.7
    >>> import shutil; shutil.rmtree(d)
    """

    def __init__(self, checklists_dir: str):
        self.checklists_dir = checklists_dir
        if not os.path.isdir(checklists_dir):
            raise FileNotFoundError(
                f"Checklists directory not found: {checklists_dir}"
            )

    # -- Internal helpers ---------------------------------------------------

    def _checklist_path(self, stage_id_short: str) -> str:
        """Resolve filename from short stage id like 'S0' or 'S1'."""
        return os.path.join(
            self.checklists_dir, f"checklist_{stage_id_short}.json"
        )

    def _load(self, stage_id_short: str) -> Dict[str, Any]:
        path = self._checklist_path(stage_id_short)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Checklist not found: {path}")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _save(self, stage_id_short: str, data: Dict[str, Any]) -> None:
        path = self._checklist_path(stage_id_short)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def _find_step(
        self, steps: List[Dict], step_id: str
    ) -> Optional[Dict[str, Any]]:
        for s in steps:
            if s["id"] == step_id:
                return s
        return None

    # -- Public API ---------------------------------------------------------

    def tick(
        self,
        stage_id_short: str,
        step_id: str,
        evidence: str,
        caller: str,
    ) -> Dict[str, Any]:
        """
        Mark a checklist step as 'done'. E5-ONLY.

        Args:
            stage_id_short: e.g. "S0", "S1", "S3"
            step_id:        e.g. "S0.1", "S1.3"
            evidence:       what proves this step is done
            caller:         identity of the calling expert

        Returns:
            dict with 'success', 'step' (updated), or 'error'
        """
        try:
            assert_caller_is_e5(caller)
        except PermissionError as e:
            return {"success": False, "error": str(e)}

        try:
            data = self._load(stage_id_short)
        except FileNotFoundError as e:
            return {"success": False, "error": str(e)}

        step = self._find_step(data["steps"], step_id)
        if step is None:
            return {
                "success": False,
                "error": f"Step '{step_id}' not found in {stage_id_short}",
            }

        if step["status"] == "done":
            return {
                "success": False,
                "error": f"Step '{step_id}' is already marked as done. "
                "Use reset() first if re-verification is needed.",
            }

        step["status"] = "done"
        step["evidence"] = evidence
        step["verified_at"] = datetime.now(timezone.utc).isoformat()
        step["verified_by"] = caller

        self._save(stage_id_short, data)
        return {"success": True, "step": step}

    def reset(
        self,
        stage_id_short: str,
        step_id: str,
        reason: str,
        caller: str,
    ) -> Dict[str, Any]:
        """
        Reset a step back to 'pending'. E5-ONLY. Used for re-verification.

        >>> import json, os, tempfile
        >>> d = tempfile.mkdtemp()
        >>> cl_dir = os.path.join(d, 'checklists')
        >>> os.makedirs(cl_dir)
        >>> s = {"stage_id": "S0_X", "council_owner": "E1", "description": "t",
        ...      "steps": [{"id": "S0.1", "action": "x", "verified_by": "E5",
        ...                 "status": "done", "evidence": "old"}]}
        >>> with open(os.path.join(cl_dir, 'checklist_S0.json'), 'w') as f:
        ...     json.dump(s, f)
        >>> mgr = ChecklistManager(cl_dir)
        >>> r = mgr.reset("S0", "S0.1", "need recheck", "E5")
        >>> r['success']
        True
        >>> r['step']['status']
        'pending'
        >>> r['step']['evidence'] is None
        True
        >>> import shutil; shutil.rmtree(d)
        """
        try:
            assert_caller_is_e5(caller)
        except PermissionError as e:
            return {"success": False, "error": str(e)}

        try:
            data = self._load(stage_id_short)
        except FileNotFoundError as e:
            return {"success": False, "error": str(e)}

        step = self._find_step(data["steps"], step_id)
        if step is None:
            return {
                "success": False,
                "error": f"Step '{step_id}' not found in {stage_id_short}",
            }

        step["status"] = "pending"
        step["evidence"] = None
        step["reset_reason"] = reason
        step["reset_at"] = datetime.now(timezone.utc).isoformat()
        step.pop("verified_at", None)

        self._save(stage_id_short, data)
        return {"success": True, "step": step}

    def get_progress(self, stage_id_short: str) -> Dict[str, Any]:
        """
        Get completion progress for a stage. Anyone can read.

        Returns:
            dict with total, done, pending, completion_pct, steps

        >>> import json, os, tempfile
        >>> d = tempfile.mkdtemp()
        >>> cl_dir = os.path.join(d, 'checklists')
        >>> os.makedirs(cl_dir)
        >>> s = {"stage_id": "S2_CLEANING", "council_owner": "E2",
        ...      "description": "t",
        ...      "steps": [
        ...          {"id": "S2.1", "action": "a", "verified_by": "E5", "status": "done", "evidence": "ok"},
        ...          {"id": "S2.2", "action": "b", "verified_by": "E5", "status": "done", "evidence": "ok"},
        ...          {"id": "S2.3", "action": "c", "verified_by": "E5", "status": "pending", "evidence": None}
        ...      ]}
        >>> with open(os.path.join(cl_dir, 'checklist_S2.json'), 'w') as f:
        ...     json.dump(s, f)
        >>> mgr = ChecklistManager(cl_dir)
        >>> p = mgr.get_progress("S2")
        >>> p['total'], p['done'], p['pending']
        (3, 2, 1)
        >>> round(p['completion_pct'], 1)
        66.7
        >>> import shutil; shutil.rmtree(d)
        """
        data = self._load(stage_id_short)
        steps = data["steps"]
        done_count = sum(1 for s in steps if s["status"] == "done")
        total = len(steps)
        return {
            "stage_id": data["stage_id"],
            "council_owner": data["council_owner"],
            "total": total,
            "done": done_count,
            "pending": total - done_count,
            "completion_pct": round(done_count / total * 100, 1)
            if total > 0
            else 0.0,
            "steps": steps,
        }

    def list_stages(self) -> List[Dict[str, Any]]:
        """
        List all available checklist stages with summary progress.

        >>> import json, os, tempfile
        >>> d = tempfile.mkdtemp()
        >>> cl_dir = os.path.join(d, 'checklists')
        >>> os.makedirs(cl_dir)
        >>> for sid in ["S0", "S1"]:
        ...     s = {"stage_id": f"{sid}_X", "council_owner": "E1",
        ...          "description": "t",
        ...          "steps": [{"id": f"{sid}.1", "action": "a",
        ...                     "verified_by": "E5", "status": "pending",
        ...                     "evidence": None}]}
        ...     with open(os.path.join(cl_dir, f'checklist_{sid}.json'), 'w') as f:
        ...         json.dump(s, f)
        >>> mgr = ChecklistManager(cl_dir)
        >>> stages = mgr.list_stages()
        >>> len(stages)
        2
        >>> all(s['total'] == 1 for s in stages)
        True
        >>> import shutil; shutil.rmtree(d)
        """
        results = []
        for fname in sorted(os.listdir(self.checklists_dir)):
            if fname.startswith("checklist_") and fname.endswith(".json"):
                short = fname.replace("checklist_", "").replace(".json", "")
                try:
                    prog = self.get_progress(short)
                    results.append(
                        {
                            "stage_id_short": short,
                            "stage_id": prog["stage_id"],
                            "council_owner": prog["council_owner"],
                            "total": prog["total"],
                            "done": prog["done"],
                            "pending": prog["pending"],
                            "completion_pct": prog["completion_pct"],
                        }
                    )
                except (FileNotFoundError, json.JSONDecodeError, KeyError):
                    pass
        return results

    def get_stage_report(self, stage_id_short: str) -> str:
        """
        Generate a markdown report for a stage's checklist status.

        >>> import json, os, tempfile
        >>> d = tempfile.mkdtemp()
        >>> cl_dir = os.path.join(d, 'checklists')
        >>> os.makedirs(cl_dir)
        >>> s = {"stage_id": "S0_SCOPE", "council_owner": "E1",
        ...      "description": "scope check",
        ...      "steps": [
        ...          {"id": "S0.1", "action": "step a", "verified_by": "E5", "status": "done", "evidence": "ok"},
        ...          {"id": "S0.2", "action": "step b", "verified_by": "E5", "status": "pending", "evidence": None}
        ...      ]}
        >>> with open(os.path.join(cl_dir, 'checklist_S0.json'), 'w') as f:
        ...     json.dump(s, f)
        >>> mgr = ChecklistManager(cl_dir)
        >>> report = mgr.get_stage_report("S0")
        >>> '50.0%' in report
        True
        >>> '[x]' in report
        True
        >>> '[ ]' in report
        True
        >>> import shutil; shutil.rmtree(d)
        """
        data = self._load(stage_id_short)
        prog = self.get_progress(stage_id_short)
        lines = [
            f"# Checklist Report: {data['stage_id']}",
            f"",
            f"**Owner:** {data['council_owner']} | "
            f"**Progress:** {prog['done']}/{prog['total']} "
            f"({prog['completion_pct']}%)",
            f"",
            f"**Description:** {data.get('description', 'N/A')}",
            f"",
            f"| Status | ID | Action | Evidence |",
            f"|--------|----|--------|----------|",
        ]
        for step in data["steps"]:
            mark = "[x]" if step["status"] == "done" else "[ ]"
            ev = step.get("evidence") or "—"
            lines.append(
                f"| {mark} | {step['id']} | {step['action']} | {ev} |"
            )
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI interface
# ---------------------------------------------------------------------------

def _cli():
    """Minimal CLI for checklist operations."""
    if len(sys.argv) < 3:
        print(
            "Usage:\n"
            "  checklist_manager.py <checklists_dir> list\n"
            "  checklist_manager.py <checklists_dir> progress <stage>\n"
            "  checklist_manager.py <checklists_dir> report <stage>\n"
            "  checklist_manager.py <checklists_dir> tick <stage> <step> <evidence> <caller>\n"
            "  checklist_manager.py <checklists_dir> reset <stage> <step> <reason> <caller>\n"
            "  checklist_manager.py <checklists_dir> selftest"
        )
        sys.exit(1)

    cl_dir = sys.argv[1]
    cmd = sys.argv[2]

    if cmd == "selftest":
        import doctest
        results = doctest.testmod(verbose=False)
        print(f"Doctest: {results.attempted} tests, {results.failed} failures")
        sys.exit(0 if results.failed == 0 else 1)

    mgr = ChecklistManager(cl_dir)

    if cmd == "list":
        stages = mgr.list_stages()
        for s in stages:
            bar = "█" * s["done"] + "░" * s["pending"]
            print(
                f"  {s['stage_id_short']:>3} [{bar}] "
                f"{s['done']}/{s['total']} ({s['completion_pct']}%) "
                f"— {s['council_owner']}"
            )

    elif cmd == "progress":
        if len(sys.argv) < 4:
            print("Usage: ... progress <stage>")
            sys.exit(1)
        prog = mgr.get_progress(sys.argv[3])
        print(json.dumps(prog, indent=2, ensure_ascii=False))

    elif cmd == "report":
        if len(sys.argv) < 4:
            print("Usage: ... report <stage>")
            sys.exit(1)
        print(mgr.get_stage_report(sys.argv[3]))

    elif cmd == "tick":
        if len(sys.argv) < 7:
            print("Usage: ... tick <stage> <step> <evidence> <caller>")
            sys.exit(1)
        result = mgr.tick(sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6])
        print(json.dumps(result, indent=2, ensure_ascii=False, default=str))

    elif cmd == "reset":
        if len(sys.argv) < 7:
            print("Usage: ... reset <stage> <step> <reason> <caller>")
            sys.exit(1)
        result = mgr.reset(sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6])
        print(json.dumps(result, indent=2, ensure_ascii=False, default=str))

    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)


if __name__ == "__main__":
    _cli()
