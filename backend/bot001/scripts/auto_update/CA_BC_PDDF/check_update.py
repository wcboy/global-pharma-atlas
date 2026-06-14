# -*- coding: utf-8 -*-
"""
Task: CA_BC_PDDF
Download BC PharmaCare Plan Drug Data File (PDDF) ZIP, extract CSV, and archive.
Source: https://www2.gov.bc.ca/gov/content/health/practitioner-professional-resources/pharmacare/health-industry-professionals/downloadable-drug-data-files
Download URL: https://www.health.gov.bc.ca/pharmacare/outgoing/pddf.zip
Update frequency: Every Tuesday morning (Wednesday if Monday is a stat holiday)
Created: 2026-03-22
"""

import os
import time
import logging
import hashlib
import zipfile
import shutil
from datetime import datetime
from pathlib import Path
import requests

# ==================== Configuration ====================
TASK_NAME = "CA_BC_PDDF"

# Fixed download URL — always points to the latest PDDF
PDDF_URL = "https://www.health.gov.bc.ca/pharmacare/outgoing/pddf.zip"
INFO_URL = "https://www2.gov.bc.ca/gov/content/health/practitioner-professional-resources/pharmacare/health-industry-professionals/downloadable-drug-data-files"

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BOT_ROOT = Path(SCRIPT_DIR).parent.parent.parent  # → BOT001/
DATA_DIR = str(BOT_ROOT / "data" / "RAW_DATA" / "CA" / "pddf")
LOG_FILE = os.path.join(SCRIPT_DIR, "update_check.log")

# Current version file (always the latest extracted CSV)
CURRENT_CSV = "pddf.csv"
# ZIP temp file
TEMP_ZIP = "pddf_download.zip"

DOWNLOAD_TIMEOUT = 120
# =======================================================

os.makedirs(DATA_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)


def calculate_file_hash(file_path: str) -> str | None:
    """Calculate MD5 hash of a file."""
    try:
        md5 = hashlib.md5()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                md5.update(chunk)
        return md5.hexdigest()
    except Exception as e:
        logging.error(f"✗ Failed to hash file: {e}")
        return None


def get_local_info() -> dict | None:
    """Get info about the current local PDDF CSV."""
    csv_path = os.path.join(DATA_DIR, CURRENT_CSV)
    if not os.path.exists(csv_path):
        logging.info("No local pddf.csv found")
        return None

    file_hash = calculate_file_hash(csv_path)
    file_size = os.path.getsize(csv_path)
    mtime = os.path.getmtime(csv_path)
    mtime_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")

    logging.info(f"✓ Local file info:")
    logging.info(f"  - Size: {file_size / 1024:.1f} KB")
    logging.info(f"  - Modified: {mtime_str}")
    logging.info(f"  - Hash: {file_hash[:16]}...")

    return {"path": csv_path, "size": file_size, "hash": file_hash, "mtime": mtime}


def download_and_extract() -> dict | None:
    """Download PDDF ZIP and extract the CSV inside."""
    zip_path = os.path.join(DATA_DIR, TEMP_ZIP)
    try:
        logging.info(f"Downloading PDDF ZIP from {PDDF_URL} ...")
        resp = requests.get(PDDF_URL, timeout=DOWNLOAD_TIMEOUT, stream=True)
        resp.raise_for_status()

        total = int(resp.headers.get("content-length", 0))
        downloaded = 0
        with open(zip_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
                downloaded += len(chunk)
                if total > 0 and downloaded % (1024 * 1024) < 8192:
                    pct = downloaded / total * 100
                    logging.info(f"  Download progress: {pct:.0f}%")

        zip_size = os.path.getsize(zip_path) / 1024
        logging.info(f"✓ ZIP downloaded: {zip_size:.1f} KB")

        # Extract CSV from ZIP
        with zipfile.ZipFile(zip_path, "r") as zf:
            csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if not csv_names:
                logging.error("✗ No CSV found inside ZIP")
                return None
            # Pick the largest CSV (should be only one)
            csv_name = csv_names[0]
            if len(csv_names) > 1:
                logging.info(f"  Multiple CSVs in ZIP: {csv_names}, using first")

            # Extract to temp location
            tmp_csv = os.path.join(DATA_DIR, f"_tmp_{csv_name}")
            with zf.open(csv_name) as src, open(tmp_csv, "wb") as dst:
                shutil.copyfileobj(src, dst)

        csv_hash = calculate_file_hash(tmp_csv)
        csv_size = os.path.getsize(tmp_csv)
        logging.info(f"✓ Extracted: {csv_name} ({csv_size / 1024:.1f} KB)")
        logging.info(f"  Hash: {csv_hash[:16]}...")

        return {
            "zip_path": zip_path,
            "csv_tmp_path": tmp_csv,
            "csv_original_name": csv_name,
            "hash": csv_hash,
            "size": csv_size,
        }

    except Exception as e:
        logging.error(f"✗ Download/extract failed: {e}")
        # Cleanup temp files
        for tmp in [zip_path, os.path.join(DATA_DIR, f"_tmp_*")]:
            if os.path.exists(tmp):
                os.remove(tmp)
        return None


def archive_and_save(remote_info: dict) -> bool:
    """Archive old CSV and save the new one."""
    current_path = os.path.join(DATA_DIR, CURRENT_CSV)
    tmp_path = remote_info["csv_tmp_path"]

    try:
        # Archive current version if it exists
        if os.path.exists(current_path):
            mtime = os.path.getmtime(current_path)
            dt = datetime.fromtimestamp(mtime)
            archive_name = f"pddf_{dt.strftime('%Y_%m_%d')}.csv"
            archive_path = os.path.join(DATA_DIR, archive_name)

            if not os.path.exists(archive_path):
                os.rename(current_path, archive_path)
                logging.info(f"📦 Archived old version: {archive_name}")
            else:
                logging.info(f"📦 Archive already exists: {archive_name}, overwriting current")
                os.remove(current_path)

        # Move new CSV into place
        os.rename(tmp_path, current_path)
        logging.info(f"✓ Saved new PDDF as {CURRENT_CSV}")

        # Cleanup ZIP
        zip_path = remote_info.get("zip_path")
        if zip_path and os.path.exists(zip_path):
            os.remove(zip_path)

        return True

    except Exception as e:
        logging.error(f"✗ Archive/save failed: {e}")
        return False


def main():
    logging.info("=" * 70)
    logging.info(f"Task: {TASK_NAME}")
    logging.info(f"Start: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logging.info("=" * 70)

    # 1. Check local file
    local_info = get_local_info()

    # 2. Download & extract remote
    remote_info = download_and_extract()
    if not remote_info:
        logging.error("Task aborted: download/extract failed")
        logging.info("=" * 70)
        return

    # 3. Compare hashes
    need_update = True
    if local_info and local_info["hash"] == remote_info["hash"]:
        logging.info("✓ Local file matches remote — no update needed")
        need_update = False
        # Cleanup temp
        tmp = remote_info["csv_tmp_path"]
        if os.path.exists(tmp):
            os.remove(tmp)
        zip_path = remote_info.get("zip_path")
        if zip_path and os.path.exists(zip_path):
            os.remove(zip_path)
    else:
        if local_info:
            logging.info("⚠ Hash mismatch — new version detected!")
        else:
            logging.info("No local file — first download")

    # 4. Archive old + save new
    if need_update:
        if archive_and_save(remote_info):
            logging.info("✓ Task complete: PDDF updated successfully")
        else:
            logging.error("✗ Task failed: could not save new file")
    else:
        logging.info("✓ Task complete: no update needed")

    logging.info(f"End: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logging.info("=" * 70)


if __name__ == "__main__":
    main()
