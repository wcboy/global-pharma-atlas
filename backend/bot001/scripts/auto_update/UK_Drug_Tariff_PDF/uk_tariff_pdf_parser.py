#!/usr/bin/env python3
"""
UK Drug Tariff PDF Parser
Extracts Part VIIIA (Basic Prices of Drugs) from Drug Tariff PDFs.

Uses pdfplumber text extraction + regex parsing.
"""

import re
import csv
import sys
import logging
from pathlib import Path

import pdfplumber

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Part VIIIA page detection
# ---------------------------------------------------------------------------
def find_part_viiia_pages(pdf: pdfplumber.PDF) -> tuple[int, int]:
    """Find the start and end pages of Part VIIIA drug listing."""
    start = None
    end = None
    in_part8a = False

    for i, page in enumerate(pdf.pages):
        text = page.extract_text() or ""
        first_500 = text[:500]

        # Detect Part VIIIA pricing pages by header pattern
        is_pricing_page = (
            "Part VIIIA" in first_500
            and "BASIC PRICES OF DRUGS" in text[:300].upper()
        )

        if is_pricing_page and not in_part8a:
            # Find the first page with actual drug data (skip the intro page)
            if _has_drug_data(text):
                start = i
                in_part8a = True
            elif start is None:
                # This might be the intro page, check next page
                next_text = pdf.pages[i + 1].extract_text() or ""
                if _has_drug_data(next_text):
                    start = i + 1
                    in_part8a = True

        elif in_part8a:
            if is_pricing_page and _has_drug_data(text):
                end = i
            elif not is_pricing_page:
                # We've left Part VIIIA
                break

    if start is None:
        raise ValueError("Could not find Part VIIIA in PDF")

    if end is None:
        end = start

    return start, end


def _has_drug_data(text: str) -> bool:
    """Check if a page contains actual drug pricing data (not just intro)."""
    # Drug data pages have lines with prices (numbers) and categories (A/C/M)
    lines = text.split("\n")
    drug_line_count = 0
    for line in lines:
        # A typical drug line ends with a category and price
        if re.search(r"\d{2,}\s+[LK]?\s*[ACM]\s*$", line):
            drug_line_count += 1
        elif re.search(r"\d{2,}\s+[LK]?\s*[ACM]\s+\S", line):
            drug_line_count += 1
    return drug_line_count >= 3


# ---------------------------------------------------------------------------
# Line-by-line parsing
# ---------------------------------------------------------------------------
# Main drug line pattern:
# Drug-name [S] quantity [unit] price [L/K] category [brand...]
DRUG_LINE_RE = re.compile(
    r"^(?P<drug>.+?)"           # Drug name (greedy but stops at S/quantity)
    r"(?:\s+(?P<special>S))?"   # Optional S (special container)
    r"\s+(?P<qty>\d[\d,.]*)"    # Quantity
    r"(?:\s+(?P<unit>ml|g|dose|sachet|sachets|tablet|tablets|capsule|capsules|"
    r"patch|patches|ampoule|ampoules|vial|vials|applicator|applicators|"
    r"device|devices|syringe|syringes|pen|pens|strip|strips|"
    r"blister|blisters|cartridge|cartridges|unit)s?)?"  # Optional unit
    r"\s+(?P<price>\d+)"        # Basic price in pence
    r"(?:\s+(?P<change>[LK]))?" # Optional L (decrease) / K (increase)
    r"\s+(?P<category>[ACM])"   # Category
    r"(?:\s+(?P<brand>.+))?"    # Optional brand name
    r"\s*$"
)

# Continuation line for same drug, different pack size:
# [S] quantity [unit] price [L/K] category [brand...]
CONT_LINE_RE = re.compile(
    r"^(?P<special>S)?"
    r"\s*(?P<qty>\d[\d,.]*)"
    r"(?:\s+(?P<unit>ml|g|dose|sachets?|tablets?|capsules?|patches?|ampoules?|"
    r"vials?|applicators?|devices?|syringes?|pens?|strips?|"
    r"blisters?|cartridges?|units?))?"
    r"\s+(?P<price>\d+)"
    r"(?:\s+(?P<change>[LK]))?"
    r"\s+(?P<category>[ACM])"
    r"(?:\s+(?P<brand>.+))?"
    r"\s*$"
)


def parse_page_text(text: str) -> list[dict]:
    """Parse a single page of Part VIIIA text into drug records."""
    lines = text.split("\n")
    records = []
    current_drug = None
    drug_buffer = []  # For multi-line drug names

    for line in lines:
        line = line.strip()

        # Skip headers and empty lines
        if not line:
            continue
        if "Part VIIIA" in line:
            continue
        if "BASIC PRICES OF DRUGS" in line.upper():
            continue
        if line.startswith("Drug") and "Quantity" in line and "Price" in line:
            continue
        if re.match(r"^\d{2}/\d{4}$", line):  # Date header like "01/2026"
            continue
        if line.isdigit() and len(line) <= 4:  # Page number
            continue
        if "Part VIIIA - Basic Prices" in line:
            continue

        # Try matching as a full drug line
        m = DRUG_LINE_RE.match(line)
        if m:
            drug_name = m.group("drug").strip()
            # Clean up drug name
            drug_name = re.sub(r"\s+", " ", drug_name)

            record = {
                "drug_name": drug_name,
                "special_container": m.group("special") == "S",
                "quantity": m.group("qty"),
                "unit": m.group("unit") or "",
                "basic_price_pence": int(m.group("price")),
                "price_change": m.group("change") or "",
                "category": m.group("category"),
                "brand": (m.group("brand") or "").strip(),
            }
            records.append(record)
            current_drug = drug_name
            drug_buffer = []
            continue

        # Try matching as a continuation line (same drug, different size)
        cm = CONT_LINE_RE.match(line)
        if cm and current_drug:
            record = {
                "drug_name": current_drug,
                "special_container": cm.group("special") == "S",
                "quantity": cm.group("qty"),
                "unit": cm.group("unit") or "",
                "basic_price_pence": int(cm.group("price")),
                "price_change": cm.group("change") or "",
                "category": cm.group("category"),
                "brand": (cm.group("brand") or "").strip(),
            }
            records.append(record)
            continue

        # This line might be a continuation of the drug name from prev line
        # or part of the brand name.
        # If it's a line with mostly text (no price/category pattern), accumulate as drug name
        if current_drug and records:
            # Check if this is a brand continuation
            last_record = records[-1]
            if last_record["brand"] and not re.search(r"\d{3,}", line):
                last_record["brand"] += " " + line
            elif not re.search(r"\d{3,}", line):
                # Could be a drug name continuation for the NEXT entry
                drug_buffer.append(line)

    return records


def parse_pdf(pdf_path: str | Path) -> list[dict]:
    """Parse an entire Drug Tariff PDF and extract Part VIIIA data."""
    pdf_path = Path(pdf_path)
    log.info(f"Opening: {pdf_path.name}")

    with pdfplumber.open(pdf_path) as pdf:
        log.info(f"  Pages: {len(pdf.pages)}")

        start, end = find_part_viiia_pages(pdf)
        log.info(f"  Part VIIIA: pages {start + 1}-{end + 1} ({end - start + 1} pages)")

        all_records = []
        for i in range(start, end + 1):
            text = pdf.pages[i].extract_text() or ""
            page_records = parse_page_text(text)
            all_records.extend(page_records)

        log.info(f"  Extracted: {len(all_records)} records")
        return all_records


def extract_year_month(pdf_path: str | Path) -> tuple[int, int]:
    """Extract year and month from filename like Drug_Tariff_2026_01.pdf"""
    name = Path(pdf_path).stem
    m = re.search(r"(\d{4})_(\d{2})", name)
    if m:
        return int(m.group(1)), int(m.group(2))
    raise ValueError(f"Cannot extract year/month from filename: {name}")


def records_to_csv(records: list[dict], output_path: str | Path,
                   year: int, month: int):
    """Write parsed records to a CSV file."""
    output_path = Path(output_path)
    fieldnames = [
        "year", "month", "drug_name", "special_container",
        "quantity", "unit", "basic_price_pence", "basic_price_gbp",
        "price_change", "category", "brand",
    ]

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in records:
            row = {
                "year": year,
                "month": month,
                **r,
                "basic_price_gbp": round(r["basic_price_pence"] / 100, 2),
            }
            writer.writerow(row)

    log.info(f"  Written: {output_path} ({len(records)} rows)")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Parse UK Drug Tariff PDF")
    parser.add_argument("pdf_path", help="Path to Drug Tariff PDF")
    parser.add_argument(
        "--output", "-o", type=str, default=None,
        help="Output CSV path (default: same dir as PDF, .csv extension)",
    )
    args = parser.parse_args()

    pdf_path = Path(args.pdf_path)
    if not pdf_path.exists():
        log.error(f"File not found: {pdf_path}")
        sys.exit(1)

    year, month = extract_year_month(pdf_path)
    records = parse_pdf(pdf_path)

    output = args.output or pdf_path.with_suffix(".csv")
    records_to_csv(records, output, year, month)


if __name__ == "__main__":
    main()
