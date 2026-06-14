#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BfArM Festbeträge Historical PDF Downloader
Downloads 2015-2023 Festbeträge PDF files from BfArM archive.

URL pattern (established from existing pdf_links.json):
  https://www.bfarm.de/SharedDocs/Downloads/DE/Arzneimittel/Zulassung/
  amInformationen/Festbetraege/{YEAR}/festbetraege-{YYYYMMDD}.pdf?__blob=publicationFile

Files are published on the 1st and 15th of each month (24 per year).
"""

import os
import sys
import json
import time
import logging
import requests
from pathlib import Path
from datetime import datetime

# -- Config --
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DOWNLOAD_DIR = PROJECT_ROOT / "data" / "RAW_DATA" / "DE"
LOG_DIR = PROJECT_ROOT / "logs" / "historical_data_expansion"
LOG_FILE = LOG_DIR / "de_download.log"

# Years to expand (2015-2023; 2024-2026 already exist)
TARGET_YEARS = range(2015, 2024)

# BfArM URL template
URL_TEMPLATE = (
    "https://www.bfarm.de/SharedDocs/Downloads/DE/Arzneimittel/"
    "Zulassung/amInformationen/Festbetraege/{year}/"
    "festbetraege-{date}.pdf?__blob=publicationFile"
)

# Anti-ban: delay between requests (seconds)
DOWNLOAD_DELAY = 5
RETRY_DELAY = 30
MAX_RETRIES = 2

# -- Logging --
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
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'de-DE,de;q=0.9,en;q=0.8',
})


def generate_dates(year):
    """Generate expected publication dates for a year (1st and 15th of each month)."""
    dates = []
    for month in range(1, 13):
        dates.append(f"{year}{month:02d}01")
        dates.append(f"{year}{month:02d}15")
    return dates


def download_file(url, filepath, retry=0):
    """Download a single PDF file with retry logic."""
    try:
        response = session.get(url, timeout=60, stream=True)
        
        if response.status_code == 200:
            content_type = response.headers.get('Content-Type', '')
            if 'pdf' not in content_type.lower() and 'octet' not in content_type.lower():
                logger.warning(f"  ⚠ Unexpected content type: {content_type}")
                # Still save if we got a 200
            
            with open(filepath, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            size_mb = filepath.stat().st_size / (1024 * 1024)
            if size_mb < 0.1:
                # Suspiciously small — probably an error page
                logger.warning(f"  ⚠ File too small ({size_mb:.2f} MB), might be error page")
                filepath.unlink()
                return False
            
            logger.info(f"  ✓ Downloaded: {filepath.name} ({size_mb:.2f} MB)")
            return True
            
        elif response.status_code == 404:
            logger.info(f"  ✗ 404 Not Found: {filepath.name}")
            return False
            
        elif response.status_code in (403, 429):
            if retry < MAX_RETRIES:
                logger.warning(f"  ⏳ Rate limited ({response.status_code}), waiting {RETRY_DELAY}s...")
                time.sleep(RETRY_DELAY)
                return download_file(url, filepath, retry + 1)
            else:
                logger.error(f"  ✗ Rate limited after {MAX_RETRIES} retries: {filepath.name}")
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
        logger.error(f"  ✗ Error downloading {filepath.name}: {e}")
        return False


def download_year(year, dry_run=False):
    """Download all Festbeträge PDFs for a given year."""
    year_dir = DOWNLOAD_DIR / str(year)
    year_dir.mkdir(parents=True, exist_ok=True)
    
    dates = generate_dates(year)
    downloaded = 0
    skipped = 0
    failed = 0
    not_found = 0
    
    logger.info(f"\n{'='*60}")
    logger.info(f"Processing year {year} ({len(dates)} expected files)")
    logger.info(f"{'='*60}")
    
    for date_str in dates:
        filename = f"festbetraege-{date_str}.pdf"
        filepath = year_dir / filename
        
        # Skip if already exists
        if filepath.exists() and filepath.stat().st_size > 100000:  # >100KB
            skipped += 1
            continue
        
        url = URL_TEMPLATE.format(year=year, date=date_str)
        
        if dry_run:
            logger.info(f"  [DRY RUN] Would download: {filename}")
            continue
        
        success = download_file(url, filepath)
        if success:
            downloaded += 1
        else:
            # Try underscore variant (some files use _ instead of -)
            alt_filename = f"festbetraege_{date_str}.pdf"
            alt_url = URL_TEMPLATE.format(year=year, date=date_str).replace(
                f"festbetraege-{date_str}", f"festbetraege_{date_str}"
            )
            alt_filepath = year_dir / alt_filename
            
            success = download_file(alt_url, alt_filepath)
            if success:
                downloaded += 1
            else:
                not_found += 1
        
        # Anti-ban delay
        time.sleep(DOWNLOAD_DELAY)
    
    logger.info(f"\nYear {year} summary:")
    logger.info(f"  Downloaded: {downloaded}")
    logger.info(f"  Already existed: {skipped}")
    logger.info(f"  Not found: {not_found}")
    
    return {'year': year, 'downloaded': downloaded, 'skipped': skipped, 'not_found': not_found}


def main():
    """Main entry point."""
    import argparse
    parser = argparse.ArgumentParser(description='Download BfArM Festbeträge historical PDFs')
    parser.add_argument('--years', nargs='+', type=int, 
                       help='Specific years to download (default: 2015-2023)')
    parser.add_argument('--dry-run', action='store_true',
                       help='Only show what would be downloaded')
    parser.add_argument('--test', action='store_true',
                       help='Test with a single file from 2023')
    args = parser.parse_args()
    
    logger.info(f"BfArM Festbeträge Historical Downloader")
    logger.info(f"Start time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"Download dir: {DOWNLOAD_DIR}")
    
    if args.test:
        # Test mode: try one file from 2023
        logger.info("\n--- TEST MODE ---")
        test_url = URL_TEMPLATE.format(year=2023, date="20230101")
        test_path = DOWNLOAD_DIR / "2023" / "festbetraege-20230101.pdf"
        test_path.parent.mkdir(parents=True, exist_ok=True)
        
        success = download_file(test_url, test_path)
        if success:
            logger.info("✓ Test successful! URL pattern works for historical data.")
        else:
            logger.error("✗ Test failed. URL pattern may not work or site is blocked.")
        return
    
    years = args.years or list(TARGET_YEARS)
    results = []
    
    for year in sorted(years):
        result = download_year(year, dry_run=args.dry_run)
        results.append(result)
    
    # Summary
    logger.info(f"\n{'='*60}")
    logger.info("FINAL SUMMARY")
    logger.info(f"{'='*60}")
    
    total_dl = sum(r['downloaded'] for r in results)
    total_skip = sum(r['skipped'] for r in results)
    total_nf = sum(r['not_found'] for r in results)
    
    for r in results:
        logger.info(f"  {r['year']}: {r['downloaded']} new, {r['skipped']} existing, {r['not_found']} not found")
    
    logger.info(f"\n  Total: {total_dl} downloaded, {total_skip} existing, {total_nf} not found")
    
    # Save results
    results_path = LOG_DIR / "de_download_results.json"
    with open(results_path, 'w') as f:
        json.dump({
            'timestamp': datetime.now().isoformat(),
            'results': results
        }, f, indent=2)
    logger.info(f"\nResults saved to: {results_path}")


if __name__ == "__main__":
    main()
