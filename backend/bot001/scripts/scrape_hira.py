#!/usr/bin/env python3
"""
HIRA Weighted-Average Price Scraper
====================================
Scrapes all xlsx attachments from:
  https://www.hira.or.kr/bbsDummy.do?pgmid=HIRAA030017000000

Uses Scrapling for HTTP requests with browser impersonation.
Downloads to: data/RAW_DATA/KR/hira_scraped/

File naming convention:
  {YYYY}_{period}_주성분별가중평균가격.xlsx
  where period = A (annual), H1 (first half), H2 (second half)
"""

import re
import os
import sys
import time
import urllib.parse
from pathlib import Path

from scrapling.fetchers import Fetcher, FetcherSession

# ── Config ──────────────────────────────────────────────────────
BASE_URL = "https://www.hira.or.kr"
LIST_URL = f"{BASE_URL}/bbsDummy.do?pgmid=HIRAA030017000000"
DETAIL_URL = f"{BASE_URL}/bbsDummy.do"
DOWNLOAD_URL = f"{BASE_URL}/bbs/bbsCDownLoad.do"

TOTAL_PAGES = 5

# Output directory
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
OUTPUT_DIR = PROJECT_ROOT / "data" / "RAW_DATA" / "KR" / "hira_scraped"

# Regex to extract downLoadBbs('apndNo','brdBltNo','brdTyNo','bltNo')
DOWNLOAD_RE = re.compile(
    r"downLoadBbs\(\s*'([^']+)'\s*,\s*'([^']+)'\s*,\s*'([^']+)'\s*,\s*'([^']+)'\s*\)"
)

# Regex to extract attachment label from surrounding HTML
# Pattern: <i class="icon-file-xls" ...></i>\n  LABEL\n  <a ... downLoadBbs(...)>
ATTACH_LABEL_RE = re.compile(
    r'icon-file-xls[^>]*>.*?</i>\s*(.*?)\s*<a[^>]*downLoadBbs',
    re.DOTALL
)

# Regex for extracting year and period from Korean title
# Patterns:
#   "2025년도 상반기" -> 2025, H1
#   "2025년 연간 및 하반기" -> 2025, A+H2
#   "2025년 연간" -> 2025, A
#   "(정정) 2021년도 상반기" -> 2021, H1 (corrected)
YEAR_RE = re.compile(r'(\d{4})년')
PERIOD_MAP = {
    '연간': 'A',
    '상반기': 'H1',
    '하반기': 'H2',
}


def classify_filename(original_name: str, title: str) -> str:
    """
    Convert Korean filename into standardized format:
      {YYYY}_{A|H1|H2}_주성분별가중평균가격.xlsx
    
    Falls back to sanitized original name if parsing fails.
    """
    # Try to extract year from filename or title
    year_match = YEAR_RE.search(original_name) or YEAR_RE.search(title)
    if not year_match:
        # Fallback: sanitize original name
        return re.sub(r'[<>:"/\\|?*]', '_', original_name)
    
    year = year_match.group(1)
    
    # Determine period from filename first, then title
    source = original_name + ' ' + title
    period = None
    for kr_period, code in PERIOD_MAP.items():
        if kr_period in source:
            period = code
            break
    
    if period is None:
        period = 'UNKNOWN'
    
    # Check for correction marker
    prefix = ''
    if '정정' in source or '수정' in source:
        prefix = '정정_'
    
    return f"{prefix}{year}_{period}_주성분별가중평균가격.xlsx"


def phase1_collect_entries(session) -> list:
    """Phase 1: Collect all brdBltNo values from list pages."""
    print(f"\n{'='*60}")
    print(f"Phase 1: Collecting entry IDs from all {TOTAL_PAGES} pages...")
    print(f"{'='*60}")
    
    entries = []
    brd_re = re.compile(r'brdBltNo=(\d+)')
    
    for page in range(1, TOTAL_PAGES + 1):
        url = f"{LIST_URL}&pageIndex={page}"
        print(f"  [Page {page}/{TOTAL_PAGES}] Fetching...")
        resp = session.get(url, stealthy_headers=True)
        # Scrapling .text can be empty; use .body for raw HTML
        raw_html = resp.body.decode('utf-8', errors='replace') if isinstance(resp.body, bytes) else str(resp.body)
        
        # Extract brdBltNo from the content area links
        # We look for links that point to detail pages
        found = set()
        for match in brd_re.finditer(raw_html):
            blt_no = match.group(1)
            found.add(blt_no)
        
        entries.extend(sorted(found, reverse=True))
        print(f"  [Page {page}/{TOTAL_PAGES}] Found {len(found)} entries")
        time.sleep(0.5)  # Be polite
    
    # Deduplicate and sort
    entries = sorted(set(entries), key=int, reverse=True)
    print(f"\n  Total unique entries: {len(entries)}")
    return entries


def phase2_parse_details(session, entries: list) -> list:
    """Phase 2: Parse each detail page for download parameters."""
    print(f"\n{'='*60}")
    print(f"Phase 2: Parsing detail pages for {len(entries)} entries...")
    print(f"{'='*60}")
    
    downloads = []
    
    for idx, blt_no in enumerate(entries, 1):
        url = (
            f"{DETAIL_URL}?pgmid=HIRAA030017000000"
            f"&brdScnBltNo=4&brdBltNo={blt_no}"
            f"&pageIndex=1&pageIndex2=1"
        )
        print(f"  [{idx}/{len(entries)}] brdBltNo={blt_no} ...", end=" ")
        resp = session.get(url, stealthy_headers=True)
        # Use raw HTML body, not parsed text
        html = resp.body.decode('utf-8', errors='replace') if isinstance(resp.body, bytes) else str(resp.body)
        
        # Extract page title for context
        title_match = re.search(r'<div class="cont">\s*<h3[^>]*>(.*?)</h3>', html, re.DOTALL)
        title = title_match.group(1).strip() if title_match else f"entry_{blt_no}"
        # Clean HTML tags from title
        title = re.sub(r'<[^>]+>', '', title).strip()
        
        # Find all downLoadBbs calls
        dl_matches = DOWNLOAD_RE.findall(html)
        
        if not dl_matches:
            print(f"⚠ No downloads found!")
            continue
        
        # Find attachment labels
        labels = ATTACH_LABEL_RE.findall(html)
        
        for dl_idx, (apnd_no, brd_blt_no, brd_ty_no, blt_no_param) in enumerate(dl_matches):
            label = labels[dl_idx].strip() if dl_idx < len(labels) else ''
            # Clean HTML tags from label
            label = re.sub(r'<[^>]+>', '', label).strip()
            
            downloads.append({
                'brdBltNo': blt_no,
                'apndNo': apnd_no,
                'brdTyNo': brd_ty_no,
                'bltNo': blt_no_param,
                'title': title,
                'label': label,
            })
        
        print(f"✓ {len(dl_matches)} attachment(s) — {title[:50]}")
        time.sleep(0.3)
    
    print(f"\n  Total attachments to download: {len(downloads)}")
    return downloads


def phase3_download(session, downloads: list):
    """Phase 3: Download all attachments."""
    print(f"\n{'='*60}")
    print(f"Phase 3: Downloading {len(downloads)} files...")
    print(f"{'='*60}")
    
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
    success = 0
    skipped = 0
    failed = 0
    
    for idx, dl in enumerate(downloads, 1):
        url = (
            f"{DOWNLOAD_URL}"
            f"?apndNo={dl['apndNo']}"
            f"&apndBrdBltNo={dl['brdBltNo']}"
            f"&apndBrdTyNo={dl['brdTyNo']}"
            f"&apndBltNo={dl['bltNo']}"
        )
        
        # Determine source name for classification
        source_name = dl['label'] if dl['label'] else dl['title']
        std_name = classify_filename(source_name, dl['title'])
        
        output_path = OUTPUT_DIR / std_name
        
        # Skip if already downloaded
        if output_path.exists() and output_path.stat().st_size > 0:
            print(f"  [{idx}/{len(downloads)}] SKIP (exists): {std_name}")
            skipped += 1
            continue
        
        print(f"  [{idx}/{len(downloads)}] Downloading: {std_name}")
        print(f"    URL: {url}")
        
        try:
            import httpx
            # Use httpx directly for binary download (scrapling is for HTML parsing)
            with httpx.Client(
                follow_redirects=True,
                timeout=60.0,
                headers={
                    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
                    'Referer': f'{BASE_URL}/bbsDummy.do?pgmid=HIRAA030017000000',
                }
            ) as client:
                resp = client.get(url)
                resp.raise_for_status()
                
                # Try to get original filename from Content-Disposition
                cd = resp.headers.get('content-disposition', '')
                if 'filename=' in cd:
                    orig_name = re.search(r'filename="?([^";\n]+)"?', cd)
                    if orig_name:
                        decoded = urllib.parse.unquote(orig_name.group(1))
                        print(f"    Original: {decoded}")
                
                # Write file
                output_path.write_bytes(resp.content)
                size_kb = len(resp.content) / 1024
                print(f"    ✓ Saved ({size_kb:.0f} KB)")
                success += 1
                
        except Exception as e:
            print(f"    ✗ FAILED: {e}")
            failed += 1
        
        time.sleep(0.5)  # Be polite
    
    print(f"\n{'='*60}")
    print(f"Download Summary")
    print(f"{'='*60}")
    print(f"  ✓ Success: {success}")
    print(f"  → Skipped: {skipped}")
    print(f"  ✗ Failed:  {failed}")
    print(f"  Total:     {success + skipped + failed}")
    print(f"  Output:    {OUTPUT_DIR}")


def main():
    print("HIRA 주성분별 가중평균가격 Scraper")
    print(f"Target: {LIST_URL}")
    print(f"Output: {OUTPUT_DIR}")
    
    with FetcherSession(impersonate='chrome') as session:
        # Phase 1: Collect all entry IDs
        entries = phase1_collect_entries(session)
        
        if not entries:
            print("ERROR: No entries found! The website structure may have changed.")
            sys.exit(1)
        
        # Phase 2: Parse detail pages
        downloads = phase2_parse_details(session, entries)
        
        if not downloads:
            print("ERROR: No download links found!")
            sys.exit(1)
    
    # Phase 3: Download files (using httpx directly for binary)
    phase3_download(None, downloads)
    
    print("\n✅ Done!")


if __name__ == '__main__':
    main()
