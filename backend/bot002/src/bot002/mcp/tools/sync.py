"""MCP tool: sync_bot001_snapshot.

Pulls current BOT001 washed-data CSVs into
`BOT002_DATA_ROOT/01_raw/bot001_snapshots/<ts>/<country>/` and writes a
manifest (_MANIFEST.json) plus refreshes the `01_raw/LATEST` pointer so
downstream tools can always find the freshest snapshot.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from bot002.config import PROJECT_ROOT
from bot002.mcp.server import mcp
from bot002.mcp.tools._common import RAW_DIR, VALID_COUNTRIES, now_ts, require_country

# Post-merge layout: cleaned CSVs live at `BOT003/data/WASHED_DATA/002_<CC>.csv`.
# PROJECT_ROOT is `BOT003/backend/bot002/`, so `parents[1]` is `BOT003/`.
# Older snapshots used `<source_root>/<CC>/.../Washed/*.csv`; we try flat first.
# Override via env `BOT001_WASHED_ROOT` or the `source_root` tool argument.
_DEFAULT_SOURCE = PROJECT_ROOT.parents[1] / "data" / "WASHED_DATA"
BOT001_WASHED_ROOT = Path(os.getenv("BOT001_WASHED_ROOT", str(_DEFAULT_SOURCE)))

# Auxiliary CSVs sit alongside the canonical `002_<CC>.csv` but use a
# different schema (e.g. NADAC for the US — Medicaid acquisition cost vs
# Medicare ASP). They get copied into a sibling snapshot dir
# `<ts>/<CC>_<LABEL>/` so the canonical resolver pipeline stays unaffected
# while the file is captured + manifest-tracked for future ingestion.
_AUX_CSVS: dict[str, list[tuple[str, str]]] = {
    "US": [("US_NADAC", "002_US_NADAC.csv")],
}


def _md5(p: Path) -> str:
    h = hashlib.md5()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _country_csvs(source_root: Path, country: str) -> list[Path]:
    """Find CSVs for a country.

    Priority:
    1. Flat layout — `<source_root>/002_<CC>.csv`
    2. Nested layout — `<source_root>/<CC>/**/*.csv` preferring any
       path that contains a `Washed` segment.
    """
    flat = source_root / f"002_{country}.csv"
    if flat.is_file():
        return [flat]
    cdir = source_root / country
    if not cdir.exists():
        return []
    washed = [p for p in cdir.rglob("*.csv") if "Washed" in p.parts]
    if washed:
        return sorted(washed)
    return sorted(cdir.rglob("*.csv"))


def _country_aux_csvs(source_root: Path, country: str) -> list[tuple[str, Path]]:
    """Return ``(label, path)`` tuples for non-canonical CSVs that must be
    captured but cannot be merged into the country's main CSV due to schema
    mismatch. Currently US has NADAC sitting next to ASP."""
    out: list[tuple[str, Path]] = []
    for label, fname in _AUX_CSVS.get(country, []):
        p = source_root / fname
        if p.is_file():
            out.append((label, p))
    return out


async def _sync_impl(
    countries: list[str] | None = None,
    source_root: str | None = None,
    raw_dir: Path | None = None,
) -> dict:
    resolved_countries = (
        [require_country(c) for c in countries] if countries else sorted(VALID_COUNTRIES)
    )
    src_root = Path(source_root) if source_root else BOT001_WASHED_ROOT
    if not src_root.exists():
        raise FileNotFoundError(f"BOT001 source root missing: {src_root}")

    target_raw_dir = raw_dir if raw_dir is not None else RAW_DIR
    ts = now_ts()
    dst = target_raw_dir / ts
    manifest = {
        "snapshot_id": ts,
        "source_root": str(src_root),
        "countries": [],
        "files": [],
    }

    for c in resolved_countries:
        files = _country_csvs(src_root, c)
        aux = _country_aux_csvs(src_root, c)
        if not files and not aux:
            manifest["countries"].append({"country": c, "file_count": 0})
            continue
        if files:
            dst_dir = dst / c
            dst_dir.mkdir(parents=True, exist_ok=True)
            for f in files:
                target = dst_dir / f.name
                shutil.copy2(f, target)
                manifest["files"].append(
                    {
                        "country": c,
                        "name": f.name,
                        "src": str(f),
                        "md5": _md5(target),
                        "size": target.stat().st_size,
                    }
                )
        for label, f in aux:
            # Labels in `_AUX_CSVS` are fully qualified (e.g. "US_NADAC") to
            # match the country-code grid in the dashboard, so we use them
            # as the snapshot subdir name directly.
            aux_dir = dst / label
            aux_dir.mkdir(parents=True, exist_ok=True)
            target = aux_dir / f.name
            shutil.copy2(f, target)
            manifest["files"].append(
                {
                    "country": c,
                    "aux_label": label,
                    "name": f.name,
                    "src": str(f),
                    "md5": _md5(target),
                    "size": target.stat().st_size,
                }
            )
        manifest["countries"].append(
            {
                "country": c,
                "file_count": len(files),
                "aux_files": [label for label, _ in aux],
            }
        )

    dst.mkdir(parents=True, exist_ok=True)
    (dst / "_MANIFEST.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))

    link = target_raw_dir.parent / "LATEST"
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(dst)

    return {
        "snapshot_id": ts,
        "path": str(dst),
        "source_root": str(src_root),
        "file_count": len(manifest["files"]),
        "countries": manifest["countries"],
    }


@mcp.tool()
async def sync_bot001_snapshot(
    countries: list[str] | None = None,
    source_root: str | None = None,
) -> dict:
    """Pull current BOT001 washed CSVs into a new snapshot directory.

    Args:
        countries: List of ISO country codes (e.g., ["AU", "JP"]). Defaults
            to all 10 countries.
        source_root: Optional override for BOT001's washed-data root. Falls
            back to `BOT001_WASHED_ROOT` env var or the repo-adjacent
            `../BOT001/data/RAW_DATA/` layout.

    Returns:
        Snapshot summary: `snapshot_id`, `path`, `source_root`, `file_count`,
        and per-country file counts.
    """
    return await _sync_impl(countries=countries, source_root=source_root)
