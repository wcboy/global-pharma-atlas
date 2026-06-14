"""Tests for MCP shared helpers."""

from __future__ import annotations

import re

import pytest


def test_require_country_uppercases_valid():
    from bot002.mcp.tools._common import require_country

    assert require_country("au") == "AU"
    assert require_country("US") == "US"


def test_require_country_rejects_unknown():
    from bot002.mcp.tools._common import require_country

    with pytest.raises(ValueError, match="Unknown country"):
        require_country("ZZ")


def test_now_ts_format():
    from bot002.mcp.tools._common import now_ts

    assert re.fullmatch(r"\d{8}_\d{6}", now_ts())


def test_latest_parquet_returns_newest(tmp_path):
    from bot002.mcp.tools._common import latest_parquet

    (tmp_path / "a.parquet").write_bytes(b"x")
    (tmp_path / "b.parquet").write_bytes(b"x")
    assert latest_parquet(tmp_path).name == "b.parquet"


def test_latest_parquet_raises_when_empty(tmp_path):
    from bot002.mcp.tools._common import latest_parquet

    with pytest.raises(FileNotFoundError):
        latest_parquet(tmp_path)


def test_latest_snapshot_dir_uses_latest_pointer(tmp_path, monkeypatch):
    from bot002.mcp.tools import _common

    raw_root = tmp_path / "01_raw"
    target = raw_root / "bot001_snapshots" / "20260101_000000"
    target.mkdir(parents=True)
    (raw_root / "LATEST").symlink_to(target)
    monkeypatch.setattr(_common, "BOT002_DATA_ROOT", tmp_path)
    monkeypatch.setattr(_common, "RAW_DIR", raw_root / "bot001_snapshots")
    assert _common.latest_snapshot_dir() == target


def test_server_module_imports():
    from bot002.mcp import server

    assert server.mcp.name == "bot002"
    # _register_all is a no-op for T20; later tasks append imports
    assert server._register_all() is None
