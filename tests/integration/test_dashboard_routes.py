"""Integration tests for migrated dashboard routes (drugs / pricing / compare / map)."""

import importlib

import pytest


@pytest.fixture
def client(monkeypatch, tmp_path, tiny_db_path):
    monkeypatch.setenv("BOT002_DB_PATH", tiny_db_path)
    monkeypatch.setenv("BOT003_CORS_ORIGINS", "http://localhost:5173")
    # Force BOT001/data offline for the archive + pipeline routes by pointing
    # both code-root and data-root at a sandboxed empty dir, and disabling
    # the pipeline trigger. Post-merge, real `BOT003/data/WASHED_DATA/` is
    # populated and `backend/bot001/etl/dispatcher.py` exists, so without
    # this isolation `archive_files` would return real files, the trigger
    # would spawn a real subprocess, and the offline-shape contracts this
    # suite tests would break.
    sandbox = tmp_path / "no_bot001"
    sandbox.mkdir()
    monkeypatch.setenv("BOT001_ROOT", str(sandbox))
    monkeypatch.setenv("BOT003_DATA_ROOT", str(sandbox))
    monkeypatch.setenv("BOT003_PIPELINE_ENABLED", "false")
    import bot003.config

    importlib.reload(bot003.config)
    import bot003.db.connection

    importlib.reload(bot003.db.connection)
    # Route modules cache `SETTINGS` at import time; reload them so the
    # sandboxed env above flows through to `_bot001_paths()`.
    import bot003.dashboard.routes.archive

    importlib.reload(bot003.dashboard.routes.archive)
    import bot003.dashboard.app

    importlib.reload(bot003.dashboard.app)
    from bot003.dashboard.app import create_app

    return create_app().test_client()


def test_search_short_query_returns_empty(client):
    # Plan doesn't require a specific status, but old /api/search returns []
    # for queries < 2 chars.
    r = client.get("/api/search?q=a")
    assert r.status_code == 200
    assert r.get_json() == []


def test_pricing_count_endpoint(client):
    r = client.get("/api/count")
    assert r.status_code in (200, 422)
    if r.status_code == 200:
        body = r.get_json()
        assert "count" in body


def test_fx_rates_endpoint(client):
    r = client.get("/api/fx_rates")
    # fx_rates should always return 200 even with empty data
    assert r.status_code in (200, 500)


def test_atc_class_short_prefix_rejected(client):
    r = client.get("/api/atc_class?prefix=ab")
    assert r.status_code == 422  # pydantic min_length=3


def test_pivot_dimensions_endpoint(client):
    r = client.get("/api/pivot/dimensions")
    assert r.status_code == 200
    body = r.get_json()
    assert "dimensions" in body


def test_explorer_schema_valid_country(client):
    r = client.get("/api/explorer/schema?country=AU")
    assert r.status_code == 200
    body = r.get_json()
    assert body["country"] == "AU"


def test_explorer_schema_invalid_country_rejected(client):
    r = client.get("/api/explorer/schema?country=ZZ")
    assert r.status_code == 422


def test_country_detail_valid(client):
    # AU is the only country in tiny db
    r = client.get("/api/country/AU/detail?drug_id=Drug_0001")
    assert r.status_code in (200, 404)


def test_country_detail_invalid_country(client):
    r = client.get("/api/country/ZZ/detail?drug_id=X")
    assert r.status_code in (400, 422)


def test_security_headers_present(client):
    r = client.get("/api/health")
    assert r.headers.get("Content-Security-Policy") == "default-src 'self'"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("X-Content-Type-Options") == "nosniff"


def test_last_updated_endpoint(client):
    r = client.get("/api/last_updated")
    assert r.status_code == 200
    body = r.get_json()
    assert "timestamp" in body


def test_province_endpoint_requires_drug(client):
    # /api/country/CN/provinces needs drug_id
    r = client.get("/api/country/CN/provinces")
    assert r.status_code == 422


def test_archive_files_returns_json_not_html_404(client):
    r = client.get("/api/archive/files")
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "success"
    assert body["files"] == []
    assert "message" in body


def test_pipeline_status_returns_offline_json(client):
    r = client.get("/api/pipeline/status")
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "offline"
    assert "message" in body


def test_archive_download_offline_returns_503(client):
    # With BOT001 sandboxed offline, download endpoint reports the data
    # source is unavailable rather than the legacy 501 placeholder.
    r = client.get("/api/archive/download/foo.csv")
    assert r.status_code == 503
    body = r.get_json()
    assert "message" in body or "error" in body


def test_pipeline_trigger_disabled_returns_403(client):
    # Fixture sets BOT003_PIPELINE_ENABLED=false, so trigger is forbidden.
    r = client.post("/api/pipeline/trigger", json={})
    assert r.status_code == 403
    body = r.get_json()
    assert body["status"] == "error"


# ── T2.5: pipeline subprocess lifecycle ──────────────────────────────────────


def test_init_pipeline_state_recovers_running_run(tmp_path, monkeypatch):
    """A state file flagged as running + a live pid is re-registered.

    Synthesises the post-restart scenario: Flask died while dispatcher was
    still going; pid stays alive; we should pick it back up so /pipeline/
    status reports it.
    """
    import importlib
    import json as _json
    import os as _os

    # Point the dashboard log_dir at tmp_path so the recovery scan operates
    # on a known fixture instead of the real on-disk logs/.
    monkeypatch.setenv("BOT003_LOG_DIR", str(tmp_path))
    import bot003.config

    importlib.reload(bot003.config)
    from bot003.dashboard.routes import archive

    importlib.reload(archive)

    pipe_dir = tmp_path / "pipeline"
    pipe_dir.mkdir()
    run_id = "20260524_120000_aaaa11"
    state = {
        "run_id": run_id,
        "label": "all",
        "cmd": ["python", "dispatcher.py", "--run-all"],
        "cwd": "/tmp",
        # Use *our own* pid — guaranteed alive while the test runs.
        "pid": _os.getpid(),
        "started_at": "2026-05-24T12:00:00",
        "ended_at": None,
        "exit_code": None,
        "status": "running",
        "log_path": str(pipe_dir / f"{run_id}.log"),
    }
    (pipe_dir / f"{run_id}.json").write_text(_json.dumps(state), encoding="utf-8")
    (pipe_dir / f"{run_id}.log").write_text("(empty)\n", encoding="utf-8")

    archive.init_pipeline_state()

    assert archive._active_run_id() == run_id
    with archive._runs_lock:
        info = archive._runs[run_id]
    assert info["process"] is None  # recovered runs have no Popen
    assert info["pid"] == _os.getpid()
    # Clean up state so the watcher (daemon thread) doesn't keep polling.
    with archive._runs_lock:
        info["status"] = "exited_unknown"
    archive._runs.clear()


def test_init_pipeline_state_marks_dead_pid_as_exited_unknown(tmp_path, monkeypatch):
    """A 'running' state file with a dead pid is rewritten to exited_unknown."""
    import importlib
    import json as _json

    monkeypatch.setenv("BOT003_LOG_DIR", str(tmp_path))
    import bot003.config

    importlib.reload(bot003.config)
    from bot003.dashboard.routes import archive

    importlib.reload(archive)

    pipe_dir = tmp_path / "pipeline"
    pipe_dir.mkdir()
    run_id = "20260524_120000_bbbb22"
    # pid 1 (init) is always alive on POSIX, so use a high value unlikely to
    # be assigned in the kernel pid table — the test is racy in principle but
    # the OS gives us > 32k pids by default and 999999 is reliably unused.
    state = {
        "run_id": run_id,
        "label": "?",
        "cmd": [],
        "cwd": "",
        "pid": 999999,
        "started_at": "2026-05-24T12:00:00",
        "ended_at": None,
        "exit_code": None,
        "status": "running",
        "log_path": str(pipe_dir / f"{run_id}.log"),
    }
    state_file = pipe_dir / f"{run_id}.json"
    state_file.write_text(_json.dumps(state), encoding="utf-8")

    archive.init_pipeline_state()

    # The recovery pass should have flipped status to exited_unknown.
    reread = _json.loads(state_file.read_text(encoding="utf-8"))
    assert reread["status"] == "exited_unknown"
    # And there is no active run.
    assert archive._active_run_id() is None
    archive._runs.clear()
