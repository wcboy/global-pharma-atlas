# -*- coding: utf-8 -*-
"""
Tests for mcp_server.py hygiene filters.

Covers:
- data_freshness / resources/list skip stray "002_FR(2).csv" style files
  whose stem isn't a valid country code.
- list_raw_files skips macOS metadata files (.DS_Store, ._*).
"""

import json
import os
import pytest

import mcp_server


@pytest.fixture
def fake_washed(tmp_path, monkeypatch):
    """Populate a throwaway WASHED_DATA dir and point mcp_server at it."""
    d = tmp_path / "WASHED_DATA"
    d.mkdir()
    for name in ("002_UK.csv", "002_CA_BC.csv", "002_FR(2).csv", "002_.csv", "not_a_country.csv"):
        (d / name).write_text("a,b\n1,2\n", encoding="utf-8")
    monkeypatch.setattr(mcp_server, "WASHED_DIR", str(d))
    return d


@pytest.fixture
def fake_raw(tmp_path, monkeypatch):
    """Populate a throwaway RAW_DATA/UK dir with macOS junk and real files."""
    raw = tmp_path / "RAW_DATA"
    (raw / "UK").mkdir(parents=True)
    (raw / "UK" / "tariff.csv").write_text("x", encoding="utf-8")
    (raw / "UK" / ".DS_Store").write_bytes(b"\x00")
    (raw / "UK" / "._resource_fork").write_bytes(b"\x00")
    monkeypatch.setattr(mcp_server, "RAW_DIR", str(raw))
    return raw


def _countries_in(result):
    payload = json.loads(result["content"][0]["text"])
    return [c["country"] for c in payload["countries"]]


def _resource_countries(result):
    return [r["uri"].split("/")[-1] for r in result["resources"] if r["uri"].startswith("bot001://washed/")]


def _file_names(result):
    payload = json.loads(result["content"][0]["text"])
    return [f["name"] for f in payload["files"]]


def test_data_freshness_skips_invalid_country_codes(fake_washed):
    """002_FR(2).csv / 002_.csv / not_a_country.csv must not appear as countries."""
    res = mcp_server._exec_data_freshness({})
    countries = _countries_in(res)
    assert "FR(2)" not in countries
    assert "" not in countries
    assert set(countries) == {"UK", "CA_BC"}


def test_resources_list_skips_invalid_country_codes(fake_washed):
    server = mcp_server.BOT001MCPServer()
    res = server._handle_resources_list({})
    countries = _resource_countries(res)
    assert "FR(2)" not in countries
    assert set(countries) == {"UK", "CA_BC"}


def test_list_raw_files_skips_macos_junk(fake_raw):
    res = mcp_server._exec_list_raw_files({"country": "UK"})
    names = _file_names(res)
    assert ".DS_Store" not in names
    assert "._resource_fork" not in names
    assert names == ["tariff.csv"]
