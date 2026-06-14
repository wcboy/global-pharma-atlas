"""Shared helpers for MCP tool implementations."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from bot002.config import BOT002_DATA_ROOT

RAW_DIR = BOT002_DATA_ROOT / "01_raw" / "bot001_snapshots"
STAGING_DIR = BOT002_DATA_ROOT / "03_staging"
WAREHOUSE_DIR = BOT002_DATA_ROOT / "04_warehouse"

VALID_COUNTRIES = {"AU", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US", "US_NADAC"}


def now_ts() -> str:
    return datetime.now(UTC).strftime("%Y%m%d_%H%M%S")


def require_country(country: str) -> str:
    c = country.upper()
    if c not in VALID_COUNTRIES:
        raise ValueError(f"Unknown country: {country}. Valid: {sorted(VALID_COUNTRIES)}")
    return c


def latest_snapshot_dir() -> Path:
    """Resolve the newest bot001 snapshot directory.

    Prefers the `01_raw/LATEST` pointer; falls back to lexicographically
    last child of `01_raw/bot001_snapshots/`.
    """
    link = RAW_DIR.parent / "LATEST"
    if link.exists():
        return link.resolve()
    candidates = sorted(p for p in RAW_DIR.glob("*") if p.is_dir())
    if not candidates:
        raise FileNotFoundError(f"No bot001 snapshot available in {RAW_DIR}")
    return candidates[-1]


def latest_parquet(directory: Path) -> Path:
    files = sorted(directory.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"No parquet in {directory}")
    return files[-1]
