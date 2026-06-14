#!/usr/bin/env python3
"""
Incremental ETL support — detect and process only new/changed raw files.
Uses MD5 hashing to track file changes and avoid reprocessing.
"""

import os
import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone
from typing import List, Dict, Optional

BOT_DIR = Path(__file__).parent.parent
RAW_DIR = BOT_DIR / "data" / "RAW_DATA"
WASHED_DIR = BOT_DIR / "data" / "WASHED_DATA"
STATE_FILE = RAW_DIR / "etl_state.json"

# File patterns to scan for each country
FILE_PATTERNS = ["*.csv", "*.xlsx", "*.xls", "*.xml", "*.zip"]

# Country-specific raw-directory overrides (relative to RAW_DIR).
# Use when a country code does not match a top-level RAW dir 1:1
# (e.g. NADAC files live at RAW_DATA/US/-NADAC/, not RAW_DATA/US_NADAC/).
COUNTRY_RAW_DIR_OVERRIDE: Dict[str, str] = {
    "US_NADAC": "US/-NADAC",
}

def compute_file_hash(file_path: str) -> str:
    """
    Compute MD5 hash of file for change detection.

    Args:
        file_path: Path to file

    Returns:
        Hexadecimal MD5 hash string
    """
    hasher = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()

def load_state() -> Dict:
    """
    Load ETL state (file hashes, last run times).

    Returns:
        Dict with 'files' and 'last_run' keys
    """
    if STATE_FILE.exists():
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {"files": {}, "last_run": {}}
    return {"files": {}, "last_run": {}}

def save_state(state: Dict) -> None:
    """
    Persist ETL state to disk.

    Args:
        state: State dict to save
    """
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)

def detect_new_files(country: str) -> List[str]:
    """
    Find new or modified raw files for a country.

    Args:
        country: Country code (e.g., "TW", "US")

    Returns:
        List of absolute file paths that are new or changed
    """
    state = load_state()
    override = COUNTRY_RAW_DIR_OVERRIDE.get(country)
    country_raw_dir = (RAW_DIR / override) if override else (RAW_DIR / country)

    if not country_raw_dir.exists():
        return []

    # Find all raw files matching patterns
    all_files = []
    for pattern in FILE_PATTERNS:
        all_files.extend(country_raw_dir.rglob(pattern))

    # Check against stored hashes
    new_files = []
    for f in all_files:
        # Skip directories
        if not f.is_file():
            continue

        file_key = str(f.relative_to(BOT_DIR))

        try:
            current_hash = compute_file_hash(str(f))
        except (OSError, IOError):
            # Skip files we can't read
            continue

        stored_hash = state["files"].get(file_key)

        if stored_hash is None or stored_hash != current_hash:
            new_files.append(str(f))

    return new_files

def update_state_after_etl(country: str, processed_files: List[str]) -> None:
    """
    Update state after successful ETL run.

    Args:
        country: Country code
        processed_files: List of files that were processed
    """
    state = load_state()

    for f in processed_files:
        try:
            file_key = str(Path(f).relative_to(BOT_DIR))
            state["files"][file_key] = compute_file_hash(f)
        except (OSError, IOError):
            continue

    state["last_run"][country] = datetime.now(timezone.utc).isoformat()
    save_state(state)

def should_run_full(country: str) -> bool:
    """
    Determine if full rebuild is needed.

    Full rebuild if:
    - No existing output file
    - State file missing

    Args:
        country: Country code

    Returns:
        True if full rebuild needed, False for incremental
    """
    output_file = WASHED_DIR / f"002_{country}.csv"
    return not output_file.exists()

def get_last_run_time(country: str) -> Optional[str]:
    """
    Get the last ETL run time for a country.

    Args:
        country: Country code

    Returns:
        ISO timestamp string or None
    """
    state = load_state()
    return state.get("last_run", {}).get(country)

def clear_country_state(country: str) -> None:
    """
    Clear state for a specific country (force full rebuild).

    Args:
        country: Country code
    """
    state = load_state()

    # Remove file entries for this country (honor raw-dir override if any)
    raw_subdir = COUNTRY_RAW_DIR_OVERRIDE.get(country, country)
    prefix = f"data/RAW_DATA/{raw_subdir}/"
    state["files"] = {k: v for k, v in state["files"].items() if not k.startswith(prefix)}

    # Remove last run time
    state["last_run"].pop(country, None)

    save_state(state)
