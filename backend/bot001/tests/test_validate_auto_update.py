#!/usr/bin/env python3
"""Tests for BOT001 auto-update script validation."""

from __future__ import annotations

import importlib.util
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "validate_auto_update.py"


def load_validator():
    spec = importlib.util.spec_from_file_location("validate_auto_update", SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_accepts_alias_directory_and_nonstandard_entrypoint(tmp_path, monkeypatch):
    validator = load_validator()
    scripts_dir = tmp_path / "scripts" / "auto_update"
    bfarm_dir = scripts_dir / "BfArM_Festbetraege_AutoUpdate"
    bfarm_dir.mkdir(parents=True)
    (bfarm_dir / "festbetraege_updater.py").write_text("print('ok')\n", encoding="utf-8")

    monkeypatch.setattr(validator, "SCRIPTS_DIR", scripts_dir)

    result = validator.validate_module("BfArM_Festbetraege")

    assert result["status"] == "OK"
    assert result["module"] == "BfArM_Festbetraege"
    assert result["script_dir"] == "BfArM_Festbetraege_AutoUpdate"
    assert result["entrypoint"] == "festbetraege_updater.py"


def test_reports_raw_only_when_no_updater_but_source_data_exists(tmp_path, monkeypatch):
    validator = load_validator()
    scripts_dir = tmp_path / "scripts" / "auto_update"
    raw_dir = tmp_path / "data" / "RAW_DATA" / "CN"
    raw_dir.mkdir(parents=True)
    (raw_dir / "002_CN_202506.xlsx").write_text("placeholder", encoding="utf-8")

    monkeypatch.setattr(validator, "SCRIPTS_DIR", scripts_dir)
    monkeypatch.setattr(validator, "DATA_ROOT", tmp_path / "data")

    result = validator.validate_module("CN_PROCUREMENT")

    assert result["status"] == "RAW_ONLY"
    assert result["module"] == "CN_PROCUREMENT"
    assert result["raw_data_exists"] is True
    assert result["entrypoint"] is None


def test_main_succeeds_with_ok_and_raw_only_modules(tmp_path, monkeypatch, capsys):
    validator = load_validator()
    scripts_dir = tmp_path / "scripts" / "auto_update"
    au_dir = scripts_dir / "AU_PBS_XML"
    au_dir.mkdir(parents=True)
    (au_dir / "check_update.py").write_text("print('ok')\n", encoding="utf-8")
    raw_dir = tmp_path / "data" / "RAW_DATA" / "CN"
    raw_dir.mkdir(parents=True)
    (raw_dir / "002_CN_202506.xlsx").write_text("placeholder", encoding="utf-8")

    monkeypatch.setattr(validator, "SCRIPTS_DIR", scripts_dir)
    monkeypatch.setattr(validator, "DATA_ROOT", tmp_path / "data")
    monkeypatch.setattr(validator, "EXPECTED_MODULES", ["AU_PBS_XML", "CN_PROCUREMENT"])

    assert validator.main() == 0
    out = capsys.readouterr().out
    assert "AU_PBS_XML: OK" in out
    assert "CN_PROCUREMENT: RAW_ONLY" in out
    assert "no module is missing" in out
