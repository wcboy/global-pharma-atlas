#!/usr/bin/env python3
"""
Generate summary report of data update and ETL run.
Shows row counts, file counts, and last modified times for each country.
"""

import sys
import json
import pandas as pd
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, List

BOT_DIR = Path(__file__).parent.parent
WASHED_DIR = BOT_DIR / "data" / "WASHED_DATA"
RAW_DIR = BOT_DIR / "data" / "RAW_DATA"

COUNTRIES = ["AU", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US", "CA_BC"]


def generate_report() -> Dict:
    """
    Generate data freshness and quality report.

    Returns:
        Dict with generated_at timestamp and per-country stats
    """
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "countries": []
    }

    for country in COUNTRIES:
        washed_file = WASHED_DIR / f"002_{country}.csv"
        raw_dir = RAW_DIR / country

        entry = {
            "country": country,
            "washed_exists": washed_file.exists(),
            "washed_rows": 0,
            "washed_columns": 0,
            "raw_files": 0,
            "last_modified": None
        }

        if washed_file.exists():
            try:
                df = pd.read_csv(washed_file, encoding="utf-8-sig", low_memory=False)
                entry["washed_rows"] = len(df)
                entry["washed_columns"] = len(df.columns)
                entry["last_modified"] = datetime.fromtimestamp(
                    washed_file.stat().st_mtime,
                    tz=timezone.utc
                ).isoformat()
            except Exception as e:
                entry["error"] = str(e)

        if raw_dir.exists():
            # Count files (exclude directories and hidden files)
            entry["raw_files"] = len([
                f for f in raw_dir.iterdir()
                if f.is_file() and not f.name.startswith('.')
            ])

        report["countries"].append(entry)

    return report


def print_report(report: Dict) -> None:
    """Print report to console."""
    print("=" * 70)
    print("BOT001 Data Update Report")
    print(f"Generated: {report['generated_at']}")
    print("=" * 70)

    total_rows = 0
    total_raw_files = 0

    for entry in report["countries"]:
        status = "[OK]" if entry["washed_rows"] > 0 else "[NO DATA]"
        rows_str = f"{entry['washed_rows']:,} rows" if entry["washed_rows"] > 0 else "NO DATA"
        modified_str = entry["last_modified"][:10] if entry["last_modified"] else "N/A"

        print(f"{status} {entry['country']:6s}: {rows_str:15s} | {entry['raw_files']:3d} raw files | modified: {modified_str}")

        total_rows += entry["washed_rows"]
        total_raw_files += entry["raw_files"]

    print("-" * 70)
    print(f"TOTAL: {total_rows:,} rows across {len(COUNTRIES)} countries, {total_raw_files} raw files")


def save_report(report: Dict) -> Path:
    """
    Save report to JSON file.

    Returns:
        Path to saved report file
    """
    report_path = BOT_DIR / "data" / "update_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)

    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    return report_path


def main() -> int:
    """Generate and display report."""
    report = generate_report()
    print_report(report)

    report_path = save_report(report)
    print(f"\nReport saved to: {report_path}")

    # Return 0 if all countries have data, 1 otherwise
    missing = [e for e in report["countries"] if e["washed_rows"] == 0]
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
