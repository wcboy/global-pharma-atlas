"""Archive + Pipeline routes — exposes the BOT001 ETL data + dispatcher.

After the BOT001+BOT002 → BOT003 merge, BOT001 lives in-repo at
``backend/bot001/`` (``BOT001_ROOT``) and the data lake at ``data/``
(``BOT003_DATA_ROOT``). Both default to in-repo paths; override only if
your layout differs. The filesystem is still the source of truth:

- ``data/WASHED_DATA/002_*.csv``               → washed-ledger files served by archive endpoints
- ``data/update_report.json``                  → per-country health snapshot
- ``data/RAW_DATA/etl_dispatch_log.json``      → recent ETL run history
- ``backend/bot001/etl/dispatcher.py``         → invoked via subprocess for trigger

Pipeline subprocess lifecycle (T2.5):
- Each spawned dispatcher gets a per-run state file at
  ``log_dir/pipeline/<run_id>.json`` mirroring (pid, cmd, started_at,
  exit_code, status). Writes are atomic (write tmp + rename).
- A daemon watcher thread per run polls ``proc.poll()`` every 5s and
  closes the log file handle as soon as the process exits — closing
  no longer waits for a UI client to call ``/progress``.
- ``init_pipeline_state()`` runs at app boot and rebuilds
  ``_runs`` from disk so Flask restarting mid-run still tracks the
  subprocess (whose pid keeps living as long as it hasn't finished).

If BOT001 is not reachable (path missing), endpoints degrade gracefully and the
React UI shows the same offline notice as before.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flask import Blueprint, abort, jsonify, request, send_from_directory

from bot003.config import SETTINGS
from bot003.dashboard._auth import require_write_token

bp = Blueprint("archive", __name__)

logger = logging.getLogger("bot003.dashboard")


# ─────────────────────────────────────────────────────────────────────────────
# Paths + static maps
# ─────────────────────────────────────────────────────────────────────────────

# Post-merge layout:
#   - data lives at BOT003/data/ (washed CSVs, update_report, ETL run log)
#   - dispatcher.py lives at BOT003/backend/bot001/etl/ (subprocess target)
WASHED_SUBPATH = Path("WASHED_DATA")
UPDATE_REPORT_SUBPATH = Path("update_report.json")
DISPATCH_LOG_SUBPATH = Path("RAW_DATA") / "etl_dispatch_log.json"
DISPATCHER_SUBPATH = Path("etl") / "dispatcher.py"


# Mirrors BOT001/etl/dispatcher.py — kept as a sanity check for trigger inputs.
# Out-of-list values still get forwarded but with a clearer 400.
BOT001_MODULE_MAP: dict[str, str] = {
    "AU_PBS_XML": "AU",
    "IT_AIFA_DRUG": "IT",
    "TW_NHI_DRUG": "TW",
    "FR_MEDICAM_ATC": "FR",
    "FR_UCD_HISTO_PRIX": "FR",
    "BfArM_Festbetraege": "DE",
    "US_CMS_DRUG": "US",
    "US_CMS_DRUG_REFINED": "US",
    "KR_HIRA": "KR",
    "CN_PROCUREMENT": "CN",
    "UK_NHS_TARIFF": "UK",
    "JP_MHLW": "JP",
    "CA_BC_PDDF": "CA_BC",
    "TR_ILACFIYATI": "TR",
    "US_NADAC_MEDICAID": "US_NADAC",
}
COUNTRY_TO_MODULE: dict[str, str] = {
    "AU": "AU_PBS_XML",
    "IT": "IT_AIFA_DRUG",
    "TW": "TW_NHI_DRUG",
    "FR": "FR_MEDICAM_ATC",
    "DE": "BfArM_Festbetraege",
    "US": "US_CMS_DRUG",
    "KR": "KR_HIRA",
    "CN": "CN_PROCUREMENT",
    "UK": "UK_NHS_TARIFF",
    "JP": "JP_MHLW",
    "CA_BC": "CA_BC_PDDF",
    "TR": "TR_ILACFIYATI",
    "US_NADAC": "US_NADAC_MEDICAID",
}

# Country codes shown in the per-country health grid. Anything in WASHED_DATA
# but not here (e.g. FR(2), 003_PPP, 003_PR) is still listed in /archive/files
# but won't appear in the pipeline grid.
GRID_COUNTRIES: list[str] = [
    "AU",
    "CA_BC",
    "CN",
    "DE",
    "FR",
    "IT",
    "JP",
    "KR",
    "TW",
    "UK",
    "US",
]
COUNTRY_LABELS: dict[str, str] = {
    "AU": "Australia",
    "CA_BC": "British Columbia (CA)",
    "CN": "China (CHE)",
    "DE": "Germany",
    "FR": "France",
    "FR(2)": "France (UCD)",
    "IT": "Italy",
    "JP": "Japan",
    "KR": "South Korea",
    "TW": "Taiwan",
    "TR": "Türkiye",
    "UK": "United Kingdom",
    "US": "United States (CMS)",
    "US_NADAC": "United States (Medicaid NADAC)",
    "PPP": "PPP Reference",
    "PR": "Pricing Reference",
}


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────


def _bot001_paths() -> dict[str, Path]:
    code_root = SETTINGS.bot001_root
    data_root = SETTINGS.data_root
    return {
        "root": code_root,
        "data_root": data_root,
        "washed": data_root / WASHED_SUBPATH,
        "update_report": data_root / UPDATE_REPORT_SUBPATH,
        "dispatch_log": data_root / DISPATCH_LOG_SUBPATH,
        "dispatcher": code_root / DISPATCHER_SUBPATH,
    }


def _bot001_offline_message() -> str:
    return (
        f"BOT001 not reachable. Code at {SETTINGS.bot001_root}, "
        f"data at {SETTINGS.data_root}. Set BOT001_ROOT / BOT003_DATA_ROOT "
        "in .env if your layout differs from the default in-repo paths."
    )


def _safe_load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _country_from_filename(filename: str) -> str:
    """Extract country code from a 00X_<CODE>.csv filename.

    e.g. ``002_CA_BC.csv`` → ``CA_BC``; ``003_PPP.csv`` → ``PPP``;
    ``002_FR(2).csv`` → ``FR(2)``.
    """
    stem = filename[:-4] if filename.endswith(".csv") else filename
    parts = stem.split("_", 1)
    return parts[1] if len(parts) > 1 else stem


# ─────────────────────────────────────────────────────────────────────────────
# Run registry — tracks active dispatcher.py subprocesses.
#
# Persisted state lives at ``log_dir/pipeline/<run_id>.json`` so Flask restart
# doesn't orphan a still-running dispatcher subprocess (pid stays alive even
# though we lose the Popen handle). Recovery + watcher kick off in
# init_pipeline_state(), called from app.create_app().
# ─────────────────────────────────────────────────────────────────────────────

_runs_lock = threading.Lock()
_runs: dict[str, dict[str, Any]] = {}
_WATCHER_INTERVAL_S = 5.0


def _new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]


def _pid_alive(pid: int | None) -> bool:
    """Cheap process liveness probe using signal 0.

    The pid namespace is intentionally local — we trust that the OS hasn't
    recycled a pid in the short window between Flask restart and recovery.
    Good enough for a single-host single-user dashboard.
    """
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def _persist_run_state(info: dict[str, Any]) -> None:
    """Atomically write the on-disk state file for a run.

    Writes to ``<run_id>.json.tmp`` then ``Path.replace`` over the target so
    a concurrent reader never sees a half-written JSON file.
    """
    state_path: Path | None = info.get("state_path")
    if state_path is None:
        return
    payload = {
        "run_id": info["run_id"],
        "label": info.get("label"),
        "cmd": info.get("cmd"),
        "cwd": info.get("cwd"),
        "pid": info.get("pid"),
        "started_at": info.get("started_at"),
        "ended_at": info.get("ended_at"),
        "exit_code": info.get("exit_code"),
        # ``status`` ∈ {"running", "exited", "exited_unknown"}.
        # "exited_unknown" = pid disappeared while we weren't looking (Flask
        # was down) so we don't have an authoritative exit code.
        "status": info.get("status", "running"),
        "log_path": str(info.get("log_path", "")),
    }
    tmp_path = state_path.with_suffix(".json.tmp")
    try:
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp_path.replace(state_path)
    except OSError as exc:
        logger.warning("failed to persist run state %s: %s", state_path, exc)


def _close_log_fh(info: dict[str, Any]) -> None:
    fh = info.get("log_fh")
    if fh is None or fh.closed:
        return
    try:
        fh.flush()
        fh.close()
    except OSError:
        pass
    info["log_fh"] = None


def _watcher_loop(run_id: str) -> None:
    """Daemon thread: polls one dispatcher run until it exits, then cleans up.

    Two flavours:
      - **Native run** (info["process"] is a Popen): poll() drives the loop.
      - **Recovered run** (info["process"] is None — Flask was restarted
        mid-run): poll pid liveness via signal-0 each cycle. We don't get
        an exit code in this case; status flips to "exited_unknown".
    """
    while True:
        with _runs_lock:
            info = _runs.get(run_id)
        if info is None:
            return

        proc: subprocess.Popen | None = info.get("process")
        if proc is not None:
            exit_code = proc.poll()
            if exit_code is not None:
                with _runs_lock:
                    info["status"] = "exited"
                    info["exit_code"] = exit_code
                    info["ended_at"] = datetime.now().isoformat()
                    _close_log_fh(info)
                    _persist_run_state(info)
                logger.info("pipeline run %s exited with code=%s", run_id, exit_code)
                return
        else:
            # Recovered run — no Popen to poll, just check the pid.
            pid = info.get("pid")
            if not _pid_alive(pid):
                with _runs_lock:
                    info["status"] = "exited_unknown"
                    info["exit_code"] = None
                    info["ended_at"] = datetime.now().isoformat()
                    _persist_run_state(info)
                logger.info(
                    "pipeline run %s (recovered, pid=%s) is no longer alive",
                    run_id,
                    pid,
                )
                return

        time.sleep(_WATCHER_INTERVAL_S)


def _start_watcher(run_id: str) -> None:
    threading.Thread(
        target=_watcher_loop, args=(run_id,), daemon=True, name=f"pipeline-watcher-{run_id}"
    ).start()


def _active_run_id() -> str | None:
    """Return the run_id of any pipeline currently in flight, else None.

    Source of truth = ``info["status"] == "running"``; watcher flips this to
    "exited" / "exited_unknown" when poll/pid check confirms termination.
    """
    with _runs_lock:
        for rid, info in _runs.items():
            if info.get("status") == "running":
                return rid
    return None


def init_pipeline_state() -> None:
    """Scan log_dir/pipeline/*.json at app boot and rebuild ``_runs``.

    Behaviour:
      - If the state file says ``status="running"`` and pid is still alive,
        re-register the run + start a watcher (no Popen handle; we just
        track pid liveness).
      - If the state file says running but pid is dead, rewrite the file to
        ``status="exited_unknown"`` so the next /pipeline/status reflects
        reality.
      - Anything else (already exited) is left alone.

    Safe to call multiple times — second call sees no running entries.
    """
    log_dir = SETTINGS.log_dir / "pipeline"
    if not log_dir.is_dir():
        return
    recovered = 0
    for state_file in sorted(log_dir.glob("*.json")):
        try:
            data = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("status") != "running":
            continue
        run_id = data.get("run_id")
        pid = data.get("pid")
        if not run_id:
            continue

        info: dict[str, Any] = {
            "run_id": run_id,
            "label": data.get("label") or "?",
            "cmd": data.get("cmd") or [],
            "cwd": data.get("cwd") or "",
            "pid": pid,
            "started_at": data.get("started_at"),
            "ended_at": data.get("ended_at"),
            "exit_code": data.get("exit_code"),
            "log_path": Path(data.get("log_path") or "/dev/null"),
            "state_path": state_file,
            "process": None,
            "log_fh": None,
            "status": "running",
        }

        if not _pid_alive(pid):
            info["status"] = "exited_unknown"
            info["ended_at"] = info["ended_at"] or datetime.now().isoformat()
            _persist_run_state(info)
            with _runs_lock:
                _runs[run_id] = info
            continue

        with _runs_lock:
            _runs[run_id] = info
        _start_watcher(run_id)
        recovered += 1

    if recovered:
        logger.info("pipeline: recovered %d in-progress run(s) from %s", recovered, log_dir)


# ─────────────────────────────────────────────────────────────────────────────
# /api/archive/files  — list washed CSVs in BOT001/data/WASHED_DATA
# ─────────────────────────────────────────────────────────────────────────────


@bp.route("/api/archive/files", methods=["GET"])
def archive_files():
    paths = _bot001_paths()
    washed_dir = paths["washed"]

    if not washed_dir.is_dir():
        return jsonify(
            {
                "status": "success",
                "files": [],
                "message": _bot001_offline_message(),
            }
        )

    files: list[dict[str, Any]] = []
    for entry in sorted(washed_dir.iterdir()):
        if not (entry.is_file() and entry.suffix == ".csv"):
            continue
        if not re.match(r"^00\d_", entry.name):
            continue
        try:
            stat = entry.stat()
        except OSError:
            continue
        country_code = _country_from_filename(entry.name)
        files.append(
            {
                "id": entry.name,
                "filename": entry.name,
                "country_code": country_code,
                "country_label": COUNTRY_LABELS.get(country_code, country_code),
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
                "last_modified": int(stat.st_mtime),
            }
        )

    return jsonify({"status": "success", "files": files})


# ─────────────────────────────────────────────────────────────────────────────
# /api/archive/download/<filename>  — stream a washed CSV
# ─────────────────────────────────────────────────────────────────────────────


@bp.route("/api/archive/download/<path:filename>", methods=["GET"])
def archive_download(filename: str):
    paths = _bot001_paths()
    washed_dir = paths["washed"]

    if not washed_dir.is_dir():
        return (
            jsonify({"status": "error", "message": _bot001_offline_message()}),
            503,
        )

    # Reject obvious traversal attempts up front; send_from_directory is the
    # real backstop (it resolves and confines to washed_dir).
    if "/" in filename or ".." in filename or filename.startswith("."):
        abort(400)
    if not filename.endswith(".csv"):
        abort(400)

    return send_from_directory(washed_dir, filename, as_attachment=True)


# ─────────────────────────────────────────────────────────────────────────────
# /api/pipeline/status  — derived from update_report.json + filesystem + log
# ─────────────────────────────────────────────────────────────────────────────


def _latest_successful_outputs(dispatch_log: list | None) -> dict[str, dict[str, Any]]:
    """Return latest successful ETL row/column counts keyed by country."""
    latest: dict[str, dict[str, Any]] = {}
    if not dispatch_log:
        return latest

    for entry in dispatch_log:
        if not isinstance(entry, dict) or entry.get("status") != "success":
            continue
        country = BOT001_MODULE_MAP.get(str(entry.get("module", "")))
        timestamp = entry.get("timestamp")
        if not country or not isinstance(timestamp, str):
            continue
        current = latest.get(country)
        if current and str(current.get("timestamp", "")) >= timestamp:
            continue
        latest[country] = {
            "timestamp": timestamp,
            "rows": entry.get("rows_produced"),
            "cols": entry.get("columns_produced"),
        }
    return latest


def _build_country_health(
    washed_dir: Path,
    report: dict | None,
    latest_outputs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Build the country health dict consumed by PipelinePanel."""
    # Index report rows by country for quick lookup.
    report_index: dict[str, dict[str, Any]] = {}
    if report and isinstance(report.get("countries"), list):
        for row in report["countries"]:
            code = row.get("country")
            if code:
                report_index[code] = row

    out: dict[str, dict[str, Any]] = {}
    for code in GRID_COUNTRIES:
        csv_path = washed_dir / f"002_{code}.csv"
        info = report_index.get(code, {})
        issues: list[str] = []

        if not csv_path.exists():
            out[code] = {
                "status": "missing",
                "rows": None,
                "cols": None,
                "file_mtime": None,
                "size_mb": 0.0,
                "issues": [f"002_{code}.csv not found"],
                "label": COUNTRY_LABELS.get(code, code),
            }
            continue

        try:
            stat = csv_path.stat()
        except OSError as exc:
            issues.append(str(exc))
            out[code] = {
                "status": "error",
                "rows": None,
                "cols": None,
                "file_mtime": None,
                "size_mb": 0.0,
                "issues": issues,
                "label": COUNTRY_LABELS.get(code, code),
            }
            continue

        latest = (latest_outputs or {}).get(code, {})
        latest_rows = latest.get("rows")
        latest_cols = latest.get("cols")
        rows = latest_rows if isinstance(latest_rows, int) else info.get("washed_rows")
        cols = latest_cols if isinstance(latest_cols, int) else info.get("washed_columns")
        stat_mtime = datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat()

        # Stale check: if washed file hasn't been touched in >14d, mark warning.
        age_days = (time.time() - stat.st_mtime) / 86400.0
        status = "ok"
        if age_days > 30:
            status = "warning"
            issues.append(f"stale ({int(age_days)}d since last update)")
        if isinstance(rows, int) and rows == 0:
            status = "error"
            issues.append("0 rows in washed file")

        out[code] = {
            "status": status,
            "rows": rows if isinstance(rows, int) else None,
            "cols": cols if isinstance(cols, int) else None,
            "file_mtime": stat_mtime,
            "size_mb": round(stat.st_size / (1024 * 1024), 2),
            "issues": issues,
            "label": COUNTRY_LABELS.get(code, code),
        }
    return out


def _build_latest_run(dispatch_log: list | None) -> dict[str, Any] | None:
    """Approximate a 'last run' from the tail of etl_dispatch_log.json.

    BOT001's log is a flat append-only list per-module dispatch — it has no
    explicit run_id. We bucket entries by their date (UTC day of timestamp)
    and treat the most recent bucket as the latest run. Good enough for the
    summary bar in PipelinePanel.
    """
    if not dispatch_log:
        return None

    def day_of(entry: dict) -> str:
        ts = entry.get("timestamp", "")
        return ts[:10] if isinstance(ts, str) else ""

    last_day = day_of(dispatch_log[-1])
    if not last_day:
        return None

    bucket = [e for e in dispatch_log if day_of(e) == last_day]
    if not bucket:
        return None

    summary = {
        "total": len(bucket),
        "success": sum(1 for e in bucket if e.get("status") == "success"),
        "failed": sum(1 for e in bucket if e.get("status") in ("failed", "error")),
        "skipped": sum(1 for e in bucket if e.get("status") == "skipped"),
        "new_files": sum(len(e.get("new_files") or []) for e in bucket),
    }

    modules: dict[str, dict[str, Any]] = {}
    for entry in bucket:
        mod = entry.get("module")
        if not mod:
            continue
        modules[mod] = {
            "status": entry.get("status", "unknown"),
            "checked_at": entry.get("timestamp", ""),
            "url": "",
            "new_files": list(entry.get("new_files") or []),
            "message": entry.get("message", ""),
        }

    return {
        "run_id": last_day,
        "start_time": bucket[0].get("timestamp", ""),
        "end_time": bucket[-1].get("timestamp", ""),
        "modules": modules,
        "summary": summary,
    }


@bp.route("/api/pipeline/status", methods=["GET"])
def pipeline_status():
    paths = _bot001_paths()

    if not paths["washed"].is_dir():
        return jsonify({"status": "offline", "message": _bot001_offline_message()})

    report = _safe_load_json(paths["update_report"])
    dispatch_log = _safe_load_json(paths["dispatch_log"])
    if not isinstance(dispatch_log, list):
        dispatch_log = None

    latest_outputs = _latest_successful_outputs(dispatch_log)
    countries = _build_country_health(
        paths["washed"],
        report if isinstance(report, dict) else None,
        latest_outputs,
    )
    latest_run = _build_latest_run(dispatch_log)

    summary = {
        "total": len(countries),
        "healthy": sum(1 for c in countries.values() if c["status"] == "ok"),
        "warnings": sum(1 for c in countries.values() if c["status"] == "warning"),
        "errors": sum(1 for c in countries.values() if c["status"] in ("error", "missing")),
    }

    return jsonify(
        {
            "status": "success",
            "latest_run": latest_run,
            "countries": countries,
            "summary": summary,
            "active_run_id": _active_run_id(),
            "scheduled": {"interval_days": 3, "mechanism": "launchd"},
        }
    )


# ─────────────────────────────────────────────────────────────────────────────
# /api/pipeline/trigger  — spawn dispatcher.py as a subprocess
# ─────────────────────────────────────────────────────────────────────────────


def _resolve_dispatcher_args(module: str | None) -> tuple[list[str], str]:
    """Return (extra_args, label) for dispatcher.py given a module hint."""
    if not module:
        return ["--run-all"], "all"

    module = module.strip()

    # 1. Direct module-name match.
    if module in BOT001_MODULE_MAP:
        return [module], module

    # 2. The React panel constructs `${code}_PBS_XML` for every country. Strip
    #    the suffix and try the COUNTRY_TO_MODULE lookup.
    candidates = [module]
    for suffix in ("_PBS_XML", "_PDDF_PBS_XML"):
        if module.endswith(suffix):
            candidates.append(module[: -len(suffix)])

    for c in candidates:
        if c in COUNTRY_TO_MODULE:
            return ["--country", c], c

    # 3. Last resort: forward as-is and let dispatcher.py reject it.
    return [module], module


@bp.route("/api/pipeline/trigger", methods=["POST"])
@require_write_token
def pipeline_trigger():
    if not SETTINGS.pipeline_enabled:
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "Pipeline trigger disabled (BOT003_PIPELINE_ENABLED=false).",
                }
            ),
            403,
        )

    paths = _bot001_paths()
    if not paths["dispatcher"].is_file():
        return (
            jsonify({"status": "error", "message": _bot001_offline_message()}),
            503,
        )

    if _active_run_id() is not None:
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "A pipeline run is already in progress.",
                    "run_id": _active_run_id(),
                }
            ),
            409,
        )

    body = request.get_json(silent=True) or {}
    module = body.get("module") or body.get("country")
    extra_args, label = _resolve_dispatcher_args(module if isinstance(module, str) else None)

    log_dir = SETTINGS.log_dir / "pipeline"
    log_dir.mkdir(parents=True, exist_ok=True)
    run_id = _new_run_id()
    log_path = log_dir / f"{run_id}.log"
    state_path = log_dir / f"{run_id}.json"

    cmd = [SETTINGS.bot001_python, str(paths["dispatcher"])] + extra_args
    env = os.environ.copy()
    env.setdefault("PYTHONUNBUFFERED", "1")

    try:
        log_fh = log_path.open("w", encoding="utf-8")
        log_fh.write(f"$ {' '.join(cmd)}\n  cwd={paths['root']}\n  label={label}\n\n")
        log_fh.flush()
        proc = subprocess.Popen(
            cmd,
            cwd=str(paths["root"]),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            env=env,
            close_fds=True,
        )
    except (OSError, ValueError) as exc:
        return (
            jsonify({"status": "error", "message": f"failed to spawn dispatcher: {exc}"}),
            500,
        )

    info: dict[str, Any] = {
        "run_id": run_id,
        "process": proc,
        "log_path": log_path,
        "log_fh": log_fh,
        "state_path": state_path,
        "label": label,
        "started_at": datetime.now().isoformat(),
        "ended_at": None,
        "exit_code": None,
        "cmd": cmd,
        "cwd": str(paths["root"]),
        "pid": proc.pid,
        "status": "running",
    }
    with _runs_lock:
        _runs[run_id] = info
    # Persist BEFORE starting the watcher so even an instantaneous-exit
    # subprocess always has a state file readable by the next /status call.
    _persist_run_state(info)
    _start_watcher(run_id)
    logger.info(
        "pipeline run %s spawned: pid=%s label=%s cmd=%s",
        run_id,
        proc.pid,
        label,
        " ".join(cmd),
    )

    return jsonify(
        {
            "status": "success",
            "run_id": run_id,
            "label": label,
            "log": str(log_path),
        }
    )


# ─────────────────────────────────────────────────────────────────────────────
# /api/pipeline/progress/<run_id>  — tail the run log + report exit status
# ─────────────────────────────────────────────────────────────────────────────

_TAIL_BYTES = 16 * 1024  # last 16KB of log


def _read_tail(path: Path, max_bytes: int = _TAIL_BYTES) -> tuple[str, int]:
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
            data = f.read()
        text = data.decode("utf-8", errors="replace")
        # Don't break mid-line at the head.
        if size > max_bytes and "\n" in text:
            text = text[text.index("\n") + 1 :]
        total_lines = text.count("\n")
        return text, total_lines
    except OSError:
        return "", 0


_MODULE_LINE = re.compile(r"\[DISPATCH\][^\n]*?:\s*([A-Z_][A-Z0-9_]*)\s*→")


@bp.route("/api/pipeline/progress/<run_id>", methods=["GET"])
def pipeline_progress(run_id: str):
    with _runs_lock:
        info = _runs.get(run_id)
        if info is None:
            log_path = None
            status = None
            exit_code = None
            recovered = False
        else:
            log_path = info.get("log_path")
            status = info.get("status")
            exit_code = info.get("exit_code")
            recovered = info.get("process") is None

    if info is None or log_path is None:
        return (
            jsonify(
                {
                    "status": "error",
                    "message": f"Unknown run_id: {run_id}",
                    "finished": True,
                    "run_id": run_id,
                }
            ),
            404,
        )

    finished = status in ("exited", "exited_unknown")
    log_tail, total_lines = _read_tail(log_path)

    current_module: str | None = None
    matches = _MODULE_LINE.findall(log_tail)
    if matches:
        current_module = matches[-1]

    # NOTE: log file handle close-out is now owned by _watcher_loop and runs
    # the instant the dispatcher exits — not on the next /progress poll.
    return jsonify(
        {
            "status": "success",
            "alive": not finished,
            "run_id": run_id,
            "log_tail": log_tail,
            "total_lines": total_lines,
            "current_module": current_module,
            "exit_code": exit_code,
            "finished": finished,
            "recovered": recovered,
            "run_status": status,
        }
    )
