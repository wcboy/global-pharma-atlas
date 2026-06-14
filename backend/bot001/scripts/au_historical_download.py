#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PBS Australia Historical XML V3 Downloader
Downloads missing PBS XML V3 schedule files from the PBS Publications Archive.

URL patterns (from archive page):
  V3 (2017-09+): https://www.pbs.gov.au/downloads/YYYY/MM/YYYY-MM-01-xml-V3.zip
  V2 (pre 2017-09): https://www.pbs.gov.au/downloads/YYYY/MM/YYYY-MM-01-xml.zip

Current RAW_DATA has: 2020-12 to 2026-02
Target: download 2017-09 to 2020-11 (V3 format, compatible with existing ETL)
"""

import os
import sys
import time
import logging
import requests
from pathlib import Path
from datetime import datetime

# -- Config --
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DOWNLOAD_DIR = PROJECT_ROOT / "data" / "RAW_DATA" / "AU"
LOG_DIR = PROJECT_ROOT / "logs" / "historical_data_expansion"
LOG_FILE = LOG_DIR / "au_download.log"

# Anti-ban settings
DOWNLOAD_DELAY = 3  # seconds between downloads
RETRY_DELAY = 15
MAX_RETRIES = 2

# -- Logging --
LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# -- Session --
session = requests.Session()
session.headers.update({
    'User-Agent': (
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/131.0.0.0 Safari/537.36'
    ),
    'Accept': '*/*',
})


def generate_targets():
    """Generate list of (year, month, url, filename) for missing V3 XML files."""
    targets = []

    # V3 files: 2017-09 to 2020-11 (2020-12 already exists)
    for year in range(2017, 2021):
        start_month = 9 if year == 2017 else 1
        end_month = 11 if year == 2020 else 12
        for month in range(start_month, end_month + 1):
            date_str = f"{year}-{month:02d}-01"
            filename = f"{date_str}-xml-V3.zip"
            url = f"https://www.pbs.gov.au/downloads/{year}/{month:02d}/{filename}"
            targets.append((year, month, url, filename))

    return targets


def download_file(url, filepath, retry=0):
    """Download a single file with retry logic."""
    try:
        response = session.get(url, timeout=120, stream=True)

        if response.status_code == 200:
            with open(filepath, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)

            size_mb = filepath.stat().st_size / (1024 * 1024)
            if size_mb < 0.5:
                logger.warning(f"  ⚠ Suspiciously small ({size_mb:.2f} MB): {filepath.name}")

            logger.info(f"  ✓ {filepath.name} ({size_mb:.1f} MB)")
            return True

        elif response.status_code == 404:
            logger.warning(f"  ✗ 404: {filepath.name}")
            return False

        elif response.status_code in (403, 429):
            if retry < MAX_RETRIES:
                logger.warning(f"  ⏳ HTTP {response.status_code}, waiting {RETRY_DELAY}s...")
                time.sleep(RETRY_DELAY)
                return download_file(url, filepath, retry + 1)
            logger.error(f"  ✗ Rate limited after retries: {filepath.name}")
            return False
        else:
            logger.warning(f"  ✗ HTTP {response.status_code}: {filepath.name}")
            return False

    except requests.exceptions.Timeout:
        if retry < MAX_RETRIES:
            logger.warning(f"  ⏳ Timeout, retrying ({retry+1}/{MAX_RETRIES})...")
            time.sleep(RETRY_DELAY)
            return download_file(url, filepath, retry + 1)
        logger.error(f"  ✗ Timeout after retries: {filepath.name}")
        return False
    except Exception as e:
        logger.error(f"  ✗ Error: {filepath.name}: {e}")
        return False


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Download PBS AU historical XML V3 files')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be downloaded')
    parser.add_argument('--test', action='store_true', help='Test with a single file')
    args = parser.parse_args()

    logger.info(f"PBS AU Historical XML V3 Downloader")
    logger.info(f"Start: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"Download dir: {DOWNLOAD_DIR}")

    targets = generate_targets()
    logger.info(f"Total targets: {len(targets)} files")

    # Filter out already-existing files
    to_download = []
    for year, month, url, filename in targets:
        filepath = DOWNLOAD_DIR / filename
        if filepath.exists() and filepath.stat().st_size > 500000:  # >500KB
            logger.info(f"  Skip (exists): {filename}")
        else:
            to_download.append((year, month, url, filename))

    logger.info(f"To download: {len(to_download)} files (skipped {len(targets) - len(to_download)} existing)")

    if args.test:
        to_download = to_download[:1]
        logger.info("--- TEST MODE: downloading 1 file only ---")

    if args.dry_run:
        for _, _, url, fn in to_download:
            logger.info(f"  [DRY] {fn}")
        return

    downloaded = 0
    failed = 0
    for year, month, url, filename in to_download:
        filepath = DOWNLOAD_DIR / filename
        logger.info(f"Downloading {filename}...")

        if download_file(url, filepath):
            downloaded += 1
        else:
            failed += 1

        time.sleep(DOWNLOAD_DELAY)

    logger.info(f"\n{'='*50}")
    logger.info(f"Done! Downloaded: {downloaded}, Failed: {failed}")
    logger.info(f"{'='*50}")


if __name__ == "__main__":
    main()
