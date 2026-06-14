"""Tests for the openapi.json export CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def test_openapi_cli_writes_valid_json(tmp_path: Path) -> None:
    out = tmp_path / "openapi.json"
    r = subprocess.run(
        [sys.executable, "-m", "bot050.api.export_openapi", "--output", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, r.stderr
    assert out.exists()
    spec = json.loads(out.read_text(encoding="utf-8"))
    assert spec["openapi"].startswith("3.")
    assert "/api/health" in spec["paths"]
    assert "/api/scenes" in spec["paths"]
    assert "/api/entities" in spec["paths"]
    assert "/api/relations" in spec["paths"]


def test_openapi_includes_error_response_schema(tmp_path: Path) -> None:
    out = tmp_path / "openapi.json"
    subprocess.run(
        [sys.executable, "-m", "bot050.api.export_openapi", "--output", str(out)],
        capture_output=True,
        text=True,
        check=True,
    )
    spec = json.loads(out.read_text(encoding="utf-8"))
    schemas = spec.get("components", {}).get("schemas", {})
    assert "ErrorResponse" in schemas
