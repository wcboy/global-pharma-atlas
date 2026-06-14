#!/usr/bin/env python3
"""
UK Drug Tariff PDF Scraper
Downloads historical Drug Tariff PDFs from NHSBSA back copies page.
"""

import re
import os
import sys
import time
import logging
import requests
from pathlib import Path
from bs4 import BeautifulSoup

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
BACK_COPIES_URL = (
    "https://www.nhsbsa.nhs.uk/pharmacies-gp-practices-and-appliance-contractors"
    "/drug-tariff/back-copies-drug-tariff"
)
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    )
}

MONTH_MAP = {
    "january": "01", "february": "02", "march": "03", "april": "04",
    "may": "05", "june": "06", "july": "07", "august": "08",
    "september": "09", "october": "10", "november": "11", "december": "12",
}

BOT_DIR = Path(__file__).resolve().parents[3]
OUTPUT_DIR = BOT_DIR / "data" / "RAW_DATA" / "UK" / "drug_tariff_pdfs"


def fetch_pdf_links() -> list[dict]:
    """Scrape the NHSBSA back copies page for PDF download links."""
    log.info(f"Fetching page: {BACK_COPIES_URL}")
    resp = requests.get(BACK_COPIES_URL, headers=HEADERS, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    links = []
    # Pattern: "Drug Tariff <Month> <Year> (PDF: ...)"
    pdf_pattern = re.compile(
        r"Drug\s+Tariff\s+(\w+)\s+(\d{4})\s*\(PDF", re.IGNORECASE
    )

    for a_tag in soup.find_all("a", href=True):
        text = a_tag.get_text(strip=True)
        m = pdf_pattern.search(text)
        if m and a_tag["href"].endswith(".pdf"):
            month_name = m.group(1).lower()
            year = m.group(2)
            month_num = MONTH_MAP.get(month_name)
            if month_num:
                # Resolve relative URLs
                href = a_tag["href"]
                if href.startswith("/"):
                    href = "https://www.nhsbsa.nhs.uk" + href
                # Clean up double-encoded spaces
                href = href.replace("%20/", "/").replace(" ", "%20")

                filename = f"Drug_Tariff_{year}_{month_num}.pdf"
                links.append({
                    "year": int(year),
                    "month": int(month_num),
                    "month_name": month_name.capitalize(),
                    "url": href,
                    "filename": filename,
                })

    # Sort by date
    links.sort(key=lambda x: (x["year"], x["month"]))
    return links


def download_pdfs(
    links: list[dict],
    output_dir: Path,
    *,
    skip_existing: bool = True,
    filter_months: list[str] | None = None,
) -> list[str]:
    """Download PDFs to output_dir. Returns list of newly downloaded files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    downloaded = []

    for item in links:
        label = f"{item['month_name']} {item['year']}"
        dest = output_dir / item["filename"]

        # Filter
        if filter_months:
            key = f"{item['year']}-{item['month']:02d}"
            if key not in filter_months:
                continue

        # Skip existing
        if skip_existing and dest.exists() and dest.stat().st_size > 100_000:
            log.info(f"  ⏭️  {label} — already exists ({dest.stat().st_size/1e6:.1f}MB)")
            continue

        log.info(f"  ⬇️  Downloading {label}...")
        try:
            resp = requests.get(
                item["url"], headers=HEADERS, stream=True, timeout=60
            )
            resp.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)
            size_mb = dest.stat().st_size / 1e6
            log.info(f"  ✅ {label} — {size_mb:.1f}MB")
            downloaded.append(item["filename"])
        except Exception as e:
            log.error(f"  ❌ {label} — {e}")

        time.sleep(1)  # Be polite

    return downloaded


def main():
    import argparse

    parser = argparse.ArgumentParser(description="UK Drug Tariff PDF Scraper")
    parser.add_argument(
        "--months", type=str, default=None,
        help="Comma-separated YYYY-MM to download (default: all)",
    )
    parser.add_argument(
        "--output-dir", type=str, default=str(OUTPUT_DIR),
        help="Output directory for PDFs",
    )
    parser.add_argument(
        "--force", action="store_true",
        help="Re-download even if file exists",
    )
    parser.add_argument(
        "--list-only", action="store_true",
        help="Only list available PDFs, don't download",
    )
    args = parser.parse_args()

    links = fetch_pdf_links()
    log.info(f"Found {len(links)} PDF links")

    if args.list_only:
        for item in links:
            exists = (Path(args.output_dir) / item["filename"]).exists()
            status = "✅" if exists else "  "
            print(f"  {status} {item['month_name']:>10} {item['year']} — {item['filename']}")
        return

    filter_months = args.months.split(",") if args.months else None
    downloaded = download_pdfs(
        links,
        Path(args.output_dir),
        skip_existing=not args.force,
        filter_months=filter_months,
    )

    log.info(f"\nDone! Downloaded {len(downloaded)} new files.")
    if downloaded:
        for f in downloaded:
            log.info(f"  + {f}")


if __name__ == "__main__":
    main()
