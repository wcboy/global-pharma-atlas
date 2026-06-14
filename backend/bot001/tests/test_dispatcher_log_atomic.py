"""Tests for T3.6: JSONL atomic write + aggregate exit code in dispatcher.

We isolate the dispatcher module's LOG_FILE paths into a tmp_path so the
real ``data/RAW_DATA/`` tree on disk is never touched.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

# Make backend/bot001/etl importable.
BOT001_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BOT001_ROOT))
sys.path.insert(0, str(BOT001_ROOT / "etl"))


@pytest.fixture()
def isolated_dispatcher(tmp_path, monkeypatch):
    """Reload `etl.dispatcher` with its log paths redirected to tmp_path."""
    from etl import dispatcher

    importlib.reload(dispatcher)

    log_dir = tmp_path / "RAW_DATA"
    log_dir.mkdir()
    monkeypatch.setattr(dispatcher, "LOG_FILE", str(log_dir / "etl_dispatch_log.json"))
    monkeypatch.setattr(dispatcher, "LOG_FILE_JSONL", str(log_dir / "etl_dispatch_log.jsonl"))
    return dispatcher


def test_append_log_creates_jsonl_and_appends_one_line(isolated_dispatcher):
    """A single _append_log call writes exactly one JSONL line."""
    isolated_dispatcher._append_log({"module": "TW_NHI_DRUG", "status": "success"})
    isolated_dispatcher._append_log({"module": "KR_HIRA", "status": "failed"})

    raw = Path(isolated_dispatcher.LOG_FILE_JSONL).read_text(encoding="utf-8")
    lines = [line for line in raw.split("\n") if line]
    assert len(lines) == 2
    e1 = json.loads(lines[0])
    e2 = json.loads(lines[1])
    assert e1["module"] == "TW_NHI_DRUG"
    assert e2["module"] == "KR_HIRA"


def test_append_log_is_append_only(isolated_dispatcher):
    """A second _append_log call must not truncate the first line.

    Atomicity proof: the file uses ``open(..., "a")`` (O_APPEND), so the
    kernel seeks to EOF before each write. We verify functionally by
    appending twice and reading back both lines intact.
    """
    isolated_dispatcher._append_log({"module": "AU_PBS_XML", "status": "success"})
    isolated_dispatcher._append_log({"module": "JP_MHLW", "status": "success"})
    isolated_dispatcher._append_log({"module": "TR_ILACFIYATI", "status": "failed"})
    lines = [
        ln
        for ln in Path(isolated_dispatcher.LOG_FILE_JSONL).read_text(encoding="utf-8").split("\n")
        if ln
    ]
    modules = [json.loads(ln)["module"] for ln in lines]
    assert modules == ["AU_PBS_XML", "JP_MHLW", "TR_ILACFIYATI"]


def test_append_log_concurrent_writers_each_get_a_full_line(isolated_dispatcher, tmp_path):
    """Two threads appending simultaneously produce two complete lines.

    Catches the kind of corruption the legacy read-modify-write path was
    prone to: interleaved bytes that produce parse-fail garbage when
    dashboards try to load_log().
    """
    import threading

    def write_n(prefix: str, count: int):
        for i in range(count):
            isolated_dispatcher._append_log({"module": f"{prefix}_{i:03d}", "status": "success"})

    t1 = threading.Thread(target=write_n, args=("A", 25))
    t2 = threading.Thread(target=write_n, args=("B", 25))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    raw = Path(isolated_dispatcher.LOG_FILE_JSONL).read_text(encoding="utf-8")
    lines = [ln for ln in raw.split("\n") if ln]
    assert len(lines) == 50
    # Every line must parse cleanly — no interleaved bytes.
    for ln in lines:
        entry = json.loads(ln)
        assert entry["status"] == "success"
        assert entry["module"].startswith("A_") or entry["module"].startswith("B_")


def test_load_log_concatenates_legacy_json_and_jsonl(isolated_dispatcher):
    """load_log() should return legacy JSON entries first, then JSONL entries.

    Documented migration behaviour — keeps existing UI tables / dashboard
    cards from "losing" history during the transition window before the
    legacy JSON file is fully retired.
    """
    legacy_path = Path(isolated_dispatcher.LOG_FILE)
    legacy_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_path.write_text(
        json.dumps(
            [{"module": "OLD1", "status": "success"}, {"module": "OLD2", "status": "skipped"}]
        ),
        encoding="utf-8",
    )
    isolated_dispatcher._append_log({"module": "NEW1", "status": "success"})

    history = isolated_dispatcher.load_log()
    assert [h["module"] for h in history] == ["OLD1", "OLD2", "NEW1"]


def test_load_log_tolerates_corrupt_jsonl_line(isolated_dispatcher):
    """One garbage line shouldn't tank the whole history."""
    jsonl_path = Path(isolated_dispatcher.LOG_FILE_JSONL)
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    jsonl_path.write_text(
        '{"module":"OK","status":"success"}\n'
        "this-is-not-json\n"
        '{"module":"ALSO-OK","status":"skipped"}\n',
        encoding="utf-8",
    )
    history = isolated_dispatcher.load_log()
    assert [h["module"] for h in history] == ["OK", "ALSO-OK"]


def test_load_log_tolerates_corrupt_legacy_json(isolated_dispatcher):
    legacy_path = Path(isolated_dispatcher.LOG_FILE)
    legacy_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_path.write_text("{this isnt json", encoding="utf-8")
    isolated_dispatcher._append_log({"module": "NEW", "status": "success"})

    history = isolated_dispatcher.load_log()
    assert [h["module"] for h in history] == ["NEW"]


def test_aggregate_exit_code_zero_when_all_succeed(isolated_dispatcher):
    results = [
        {"module": "AU", "status": "success"},
        {"module": "JP", "status": "skipped"},
        {"module": "TR", "status": "empty"},
    ]
    assert isolated_dispatcher._aggregate_exit_code(results) == 0


def test_aggregate_exit_code_nonzero_on_any_failure(isolated_dispatcher):
    results = [
        {"module": "AU", "status": "success"},
        {"module": "KR", "status": "failed", "message": "boom"},
        {"module": "JP", "status": "skipped"},
    ]
    assert isolated_dispatcher._aggregate_exit_code(results) == 1


def test_aggregate_exit_code_handles_empty_list(isolated_dispatcher):
    """Edge case: empty results = no failures = 0."""
    assert isolated_dispatcher._aggregate_exit_code([]) == 0
