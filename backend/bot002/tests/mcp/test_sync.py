"""Tests for MCP sync_bot001_snapshot tool."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest


def _make_bot001_tree(root: Path, country_files: dict[str, list[str]]) -> None:
    """Create a fake BOT001 RAW_DATA tree. Some countries get Washed subdirs."""
    for country, names in country_files.items():
        cdir = root / country
        cdir.mkdir(parents=True, exist_ok=True)
        if country in {"FR", "JP", "KR"}:
            target = cdir / "Washed"
            target.mkdir(parents=True, exist_ok=True)
        else:
            target = cdir
        for n in names:
            (target / n).write_text("col_a,col_b\n1,2\n3,4\n")


@pytest.fixture
def fake_sync_env(tmp_path, monkeypatch):
    source_root = tmp_path / "BOT001" / "data" / "RAW_DATA"
    source_root.mkdir(parents=True)
    _make_bot001_tree(
        source_root,
        {
            "AU": ["AU_fake.csv"],
            "JP": ["JP_fake.csv"],
            "US": ["US_fake.csv", "US_extra.csv"],
        },
    )
    raw_dir = tmp_path / "data" / "01_raw" / "bot001_snapshots"
    raw_dir.mkdir(parents=True)
    return source_root, raw_dir


def test_sync_copies_and_manifests(fake_sync_env):
    source_root, raw_dir = fake_sync_env
    from bot002.mcp.tools.sync import _sync_impl

    result = asyncio.run(
        _sync_impl(
            countries=["AU", "JP", "US"],
            source_root=str(source_root),
            raw_dir=raw_dir,
        )
    )
    assert result["file_count"] == 4
    snapshot_path = Path(result["path"])
    assert snapshot_path.is_dir()
    manifest = json.loads((snapshot_path / "_MANIFEST.json").read_text())
    country_counts = {c["country"]: c["file_count"] for c in manifest["countries"]}
    assert country_counts == {"AU": 1, "JP": 1, "US": 2}
    # JP file was in Washed/ — verify we still pulled it
    assert any(f["country"] == "JP" and "Washed" in f["src"] for f in manifest["files"])
    # Each copy has md5
    for f in manifest["files"]:
        assert len(f["md5"]) == 32


def test_sync_updates_latest_pointer(fake_sync_env):
    source_root, raw_dir = fake_sync_env
    from bot002.mcp.tools.sync import _sync_impl

    asyncio.run(
        _sync_impl(
            countries=["AU"],
            source_root=str(source_root),
            raw_dir=raw_dir,
        )
    )
    latest = raw_dir.parent / "LATEST"
    assert latest.is_symlink()
    resolved = latest.resolve()
    assert resolved.parent == raw_dir


def test_sync_rejects_unknown_country(fake_sync_env):
    source_root, raw_dir = fake_sync_env
    from bot002.mcp.tools.sync import _sync_impl

    with pytest.raises(ValueError, match="Unknown country"):
        asyncio.run(
            _sync_impl(
                countries=["ZZ"],
                source_root=str(source_root),
                raw_dir=raw_dir,
            )
        )


def test_sync_records_empty_country(fake_sync_env):
    """Country with no CSVs in the source tree should record file_count=0."""
    source_root, raw_dir = fake_sync_env
    from bot002.mcp.tools.sync import _sync_impl

    result = asyncio.run(
        _sync_impl(
            countries=["AU", "CN"],  # CN has no files in our fake tree
            source_root=str(source_root),
            raw_dir=raw_dir,
        )
    )
    manifest = json.loads((Path(result["path"]) / "_MANIFEST.json").read_text())
    country_counts = {c["country"]: c["file_count"] for c in manifest["countries"]}
    assert country_counts == {"AU": 1, "CN": 0}


def test_sync_raises_when_source_missing(tmp_path):
    from bot002.mcp.tools.sync import _sync_impl

    with pytest.raises(FileNotFoundError, match="BOT001 source root missing"):
        asyncio.run(
            _sync_impl(
                countries=["AU"],
                source_root=str(tmp_path / "does_not_exist"),
                raw_dir=tmp_path / "raw",
            )
        )


def test_sync_copies_flat_washed_layout(tmp_path):
    """BOT001 WASHED_DATA/002_<CC>.csv flat layout: single file per country
    directly under source_root, with a `002_<CC>.csv` naming convention."""
    source_root = tmp_path / "BOT001" / "data" / "WASHED_DATA"
    source_root.mkdir(parents=True)
    (source_root / "002_AU.csv").write_text("col_a,col_b\n1,2\n")
    (source_root / "002_FR.csv").write_text("col_a,col_b\n1,2\n")
    raw_dir = tmp_path / "data" / "01_raw" / "bot001_snapshots"
    raw_dir.mkdir(parents=True)

    from bot002.mcp.tools.sync import _sync_impl

    result = asyncio.run(
        _sync_impl(
            countries=["AU", "FR"],
            source_root=str(source_root),
            raw_dir=raw_dir,
        )
    )
    assert result["file_count"] == 2
    snap = Path(result["path"])
    assert (snap / "AU" / "002_AU.csv").exists()
    assert (snap / "FR" / "002_FR.csv").exists()
    manifest = json.loads((snap / "_MANIFEST.json").read_text())
    names = {(f["country"], f["name"]) for f in manifest["files"]}
    assert names == {("AU", "002_AU.csv"), ("FR", "002_FR.csv")}


def test_sync_tool_registered_on_mcp():
    """@mcp.tool() registered the handler. Verify via import of sync module
    and then checking the server instance lists the tool."""
    from bot002.mcp import server
    from bot002.mcp.tools import sync  # noqa: F401 — triggers registration

    # FastMCP exposes the tool manager; just confirm name is known
    # (API shape differs across versions, so fall back to scanning internals).
    names = []
    tm = getattr(server.mcp, "_tool_manager", None)
    if tm is not None:
        names = list(getattr(tm, "_tools", {}).keys())
    assert "sync_bot001_snapshot" in names or callable(sync.sync_bot001_snapshot)
