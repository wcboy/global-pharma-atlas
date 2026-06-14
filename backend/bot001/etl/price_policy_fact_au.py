#!/usr/bin/env python3
"""
ETL: Australia (AU) PBS XML V3
RAW  -> data/RAW_DATA/AU/*.zip (YYYY-MM-DD-xml-V3.zip)
OUT  -> data/WASHED_DATA/002_AU.csv
Source -> www.pbs.gov.au

Mapping notes:
  - Each ZIP contains one XML (PBS schema V3)
  - Extract prescribing-rule and product-listing from XML
  - Follow reference chain: product-listing -> tpp-reference -> tpp -> organisation-reference -> organisations-list for manufacturer
  - Extract prices from `manufacturer` price container (to-pharmacist, pharmacist, dpmq)
  - Extract ex-manufacturer price from `reimbursement`

Refactored to use shared utilities from etl.common.
Supports both full and incremental processing modes.
"""

import os
import glob
import re
import zipfile
import tempfile
import shutil
import pandas as pd
from lxml import etree
from typing import List, Optional

# Import shared utilities
from common import (
    setup_logger,
    validate_output,
    write_output,
)

# ─── Path Configuration ──────────────────────────────────────────────────────
BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

INPUT_DIR = os.path.join(BOT_DIR, "data", "RAW_DATA", "AU")
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_AU.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "AU"
CURRENCY = "AUD"
SOURCE = "www.pbs.gov.au"

# Deduplication keys for incremental mode
# Note: Using AU_Item_Code as the primary identifier (matches PBS item code)
DEDUP_KEYS = ["AU_Item_Code", "Year", "Month"]

# XML Namespaces
XML_NS = "http://www.w3.org/XML/1998/namespace"
XLINK = "http://www.w3.org/1999/xlink"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"

# Output column order
OUTPUT_COLUMNS = [
    "Country",
    "Currency",
    "Source",
    "Year",
    "Month",
    "original_drug_name",
    "AU_Item_Code",
    "AU_Program_Code",
    "AU_ATC_Code",
    "AU_Restriction_Level",
    "AU_Brand_Name",
    "AU_Manufacturer_Code",
    "AU_Pack_Size",
    "AU_Presentation_Name",
    "AU_Presentation_Strength_Value",
    "AU_Presentation_Strength_Unit",
    "AU_Presentation_Pack_Size",
    "AU_Presentation_Source",
    "AU_Pricing_Content_Value",
    "AU_Pricing_Content_Unit",
    "AU_Max_Quantity",
    "AU_Repeats",
    "AU_Price_ExManuf_CEMP",
    "AU_Price_To_Pharmacist",
    "AU_Price_Pharmacist",
    "AU_Price_DPMQ",
]

# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Helper Functions ─────────────────────────────────────────────────────────
def ln(el) -> str:
    """
    Get local name of XML element (without namespace).

    Args:
        el: lxml element

    Returns:
        Tag name without namespace prefix
    """
    tag = el.tag
    return tag.split("}")[1] if "}" in tag else tag


def _resource_tail(resource: str) -> str:
    """Return the final path/fragment segment from an RDF resource URI."""
    if not resource:
        return ""
    return resource.rstrip("/#").rsplit("/", 1)[-1].rsplit("#", 1)[-1]


def _direct_child(el, name: str):
    for child in el:
        if ln(child) == name:
            return child
    return None


def _direct_text(el, name: str) -> str:
    child = _direct_child(el, name)
    return child.text.strip() if child is not None and child.text else ""


def _extract_content(el) -> tuple[str, str]:
    """Extract direct PBS <content unit>value</content> as value + unit."""
    content = _direct_child(el, "content")
    if content is None or not content.text:
        return "", ""
    unit = _resource_tail(content.get(f"{{{RDF}}}resource", ""))
    return content.text.strip(), unit


def _extract_brand_value(el) -> str:
    brand = _direct_child(el, "brand-name")
    if brand is None:
        return ""
    for child in brand.iter():
        if ln(child) == "value" and child.text:
            return child.text.strip()
    return ""


def _extract_first_strength(text: str) -> tuple[str, str]:
    """Best-effort presentation strength fallback from PBS preferred-term text."""
    if not text:
        return "", ""
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*(mg|g|mcg|µg|ug|microgram|micrograms|ng|ml|mL|l|L|%)",
        text,
        flags=re.IGNORECASE,
    )
    if not m:
        return "", ""
    return m.group(1), m.group(2).lower().replace("µg", "mcg").replace("ug", "mcg")


def parse_pbs_xml(xml_path: str, year: int, month: int) -> List[dict]:
    """
    Parse a single PBS XML file and extract drug pricing records.

    Args:
        xml_path: Path to the XML file
        year: Year to assign to extracted records
        month: Month to assign to extracted records

    Returns:
        List of dictionaries, each representing one drug pricing record
    """
    parser = etree.XMLParser(huge_tree=True)
    tree = etree.parse(xml_path, parser=parser)
    root = tree.getroot()

    # 1. Build organization index (xml:id -> title)
    org_map: dict = {}
    for el in root.iter():
        if ln(el) == "organisations-list":
            for org in el:
                oid = org.get(f"{{{XML_NS}}}id", "")
                title = ""
                for child in org:
                    if ln(child) in ("title", "name", "prefLabel") and child.text:
                        title = child.text.strip()
                if oid and title:
                    org_map[oid] = title
            break

    # 2. Build PBS medicine product indexes.
    #
    # PBS V3 product-listing rows may point at tpuu-reference rather than
    # tpp-reference. The older parser only followed tpp, which collapsed many
    # oncology rows to the ingredient name (e.g. "pembrolizumab") and lost
    # the vial strength. Preserve the preferred term and content from all
    # product node levels that can be referenced by product-listing.
    product_map: dict = {}
    for el in root.iter():
        tag = ln(el)
        if tag in ("tpuu", "tpp", "mpuu", "mpp"):
            tid = el.get(f"{{{XML_NS}}}id", "")
            term, pack, org_ref = "", "", ""
            for child in el:
                cname = ln(child)
                if cname == "preferred-term" and child.text:
                    term = child.text.strip()
                elif cname == "pack-size" and child.text:
                    pack = child.text.strip()
                elif cname == "organisation-reference":
                    href = child.get(f"{{{XLINK}}}href", "")
                    org_ref = href.lstrip("#")
            content_value, content_unit = _extract_content(el)
            brand_value = _extract_brand_value(el)
            if tid:
                product_map[tid] = {
                    "term": term,
                    "brand": brand_value,
                    "pack": pack,
                    "org_ref": org_ref,
                    "content_value": content_value,
                    "content_unit": content_unit,
                    "tag": tag,
                }

    rows = []

    # 3. Extract main data: iterate prescribing-rule
    for pr in root.iter():
        if ln(pr) != "prescribing-rule":
            continue

        gen_name = ""
        atc_code = ""
        item_code = ""
        fallback_code = ""
        max_qty = ""
        repeats = ""
        restrict_level = "Unrestricted"
        prog_code = ""

        # Program Code (from parent program element)
        ancestors = pr.xpath("ancestor::*[local-name()='program']")
        if ancestors:
            for sub in ancestors[0].iter():
                if ln(sub) == "code" and sub.text:
                    prog_code = sub.text.strip()
                    break

        # Iterate prescribing-rule contents
        for el in pr.iter():
            name = ln(el)
            if name == "code" and el.text:
                code_text = el.text.strip()
                resource = el.get(f"{{{RDF}}}resource", "")
                if not fallback_code:
                    fallback_code = code_text
                if not item_code and _resource_tail(resource) == "item":
                    item_code = code_text
            elif name == "preferred-term" and not gen_name and el.text:
                gen_name = el.text.strip()
            elif name == "ATC" and not atc_code:
                for sub in el:
                    if ln(sub) == "code" and sub.text:
                        atc_code = sub.text.strip()
                        break
            elif name in ("maximum-quantity", "maximum-prescribable") and not max_qty:
                for sub in el.iter():
                    if ln(sub) == "value" and sub.text:
                        max_qty = sub.text.strip()
                        break
                if not max_qty and el.text:
                    max_qty = el.text.strip()
            elif name in ("number-of-repeats", "number-repeats") and not repeats:
                for sub in el.iter():
                    if ln(sub) == "value" and sub.text:
                        repeats = sub.text.strip()
                        break
                if not repeats and el.text:
                    repeats = el.text.strip()
            elif name == "benefit-type":
                href = el.get(f"{{{XLINK}}}href", "")
                if href:
                    if "authority" in href.lower():
                        restrict_level = "Authority Required"
                    elif "restricted" in href.lower():
                        restrict_level = "Restricted"
                else:
                    restrict_level = href.split("/")[-1]

        if not item_code:
            item_code = fallback_code

        # Iterate product-listing
        for pl in pr.iter():
            if ln(pl) != "product-listing":
                continue

            product_ref = ""
            product_ref_kind = ""
            ex_manuf = ""
            prices = {}
            brand = gen_name
            pack = ""
            manufacturer = ""
            presentation_name = ""
            presentation_strength_value = ""
            presentation_strength_unit = ""
            presentation_pack_size = ""
            presentation_source = ""
            pricing_content_value = ""
            pricing_content_unit = ""

            for child in pl:
                name = ln(child)
                if name in ("tpuu-reference", "tpp-reference", "mpp-reference", "mpuu-reference"):
                    href = child.get(f"{{{XLINK}}}href", "")
                    if href and not product_ref:
                        product_ref = href.lstrip("#")
                        product_ref_kind = name
                elif name == "reimbursement":
                    pricing_content_value, pricing_content_unit = _extract_content(child)
                    for sub in child.iter():
                        if ln(sub) == "ex-manufacturer":
                            for amt in sub.iter():
                                if ln(amt) == "amount" and amt.text:
                                    ex_manuf = amt.text.strip()
                                    break
                elif name == "manufacturer":
                    if not pricing_content_value:
                        pricing_content_value, pricing_content_unit = _extract_content(child)
                    # This node is a price container
                    for sub in child:
                        sname = ln(sub)
                        for amt in sub.iter():
                            if ln(amt) == "amount" and amt.text:
                                prices[sname] = amt.text.strip()
                                break

            # Parse PBS product reference to get presentation, pack and manufacturer.
            if product_ref and product_ref in product_map:
                product_info = product_map[product_ref]
                if product_info["term"]:
                    brand = product_info["term"]
                    presentation_name = product_info["term"]
                elif product_info["brand"]:
                    brand = product_info["brand"]
                    presentation_name = product_info["brand"]
                if product_info["pack"]:
                    pack = product_info["pack"]
                    presentation_pack_size = product_info["pack"]
                if product_info["content_value"]:
                    presentation_strength_value = product_info["content_value"]
                    presentation_strength_unit = product_info["content_unit"]
                presentation_source = "AU_PBS_" + product_ref_kind.replace("-", "_").upper()
                org_ref = product_info["org_ref"]
                if org_ref and org_ref in org_map:
                    manufacturer = org_map[org_ref]

            if not presentation_name:
                presentation_name = brand
            if not presentation_strength_value:
                if pricing_content_value:
                    presentation_strength_value = pricing_content_value
                    presentation_strength_unit = pricing_content_unit
                    presentation_source = presentation_source or "AU_PBS_REIMBURSEMENT_CONTENT"
                else:
                    presentation_strength_value, presentation_strength_unit = (
                        _extract_first_strength(presentation_name)
                    )
                    if presentation_strength_value:
                        presentation_source = presentation_source or "AU_PBS_PRESENTATION_TEXT"

            # Fallback: try to extract organisation-reference from pl itself
            if not manufacturer:
                for mfr_node in pl.xpath(".//*[local-name()='organisation-reference']"):
                    href = mfr_node.get(f"{{{XLINK}}}href", "")
                    org_ref = href.lstrip("#")
                    if org_ref in org_map:
                        manufacturer = org_map[org_ref]
                        break

            row = {
                "Country": COUNTRY,
                "Currency": CURRENCY,
                "Source": SOURCE,
                "Year": int(year),
                "Month": int(month),
                "original_drug_name": brand,  # Preserve original brand/product name
                "AU_Item_Code": item_code,
                "AU_Program_Code": prog_code,
                "AU_ATC_Code": atc_code,
                "AU_Restriction_Level": restrict_level,
                "AU_Brand_Name": brand,
                "AU_Manufacturer_Code": manufacturer,
                "AU_Pack_Size": pack,
                "AU_Presentation_Name": presentation_name,
                "AU_Presentation_Strength_Value": presentation_strength_value,
                "AU_Presentation_Strength_Unit": presentation_strength_unit,
                "AU_Presentation_Pack_Size": presentation_pack_size,
                "AU_Presentation_Source": presentation_source,
                "AU_Pricing_Content_Value": pricing_content_value,
                "AU_Pricing_Content_Unit": pricing_content_unit,
                "AU_Max_Quantity": max_qty,
                "AU_Repeats": repeats,
                "AU_Price_ExManuf_CEMP": ex_manuf,
                "AU_Price_To_Pharmacist": prices.get("to-pharmacist", ""),
                "AU_Price_Pharmacist": prices.get("pharmacist", ""),
                "AU_Price_DPMQ": prices.get("dpmq", ""),
            }
            rows.append(row)

    return rows


def _process_zip_file(zip_path: str) -> Optional[List[dict]]:
    """
    Process a single PBS ZIP file and extract records.

    Args:
        zip_path: Path to the ZIP file

    Returns:
        List of extracted records, or None if processing failed
    """
    filename = os.path.basename(zip_path)
    date_match = re.search(r"(\d{4})-(\d{2})-(\d{2})", filename)
    if not date_match:
        logger.warning(f"Cannot extract date from filename: {filename}")
        return None

    year, month = date_match.group(1), date_match.group(2)
    logger.info(f"Processing: {filename} ({year}-{month})")

    tmpdir = tempfile.mkdtemp()
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(tmpdir)

        xml_files = glob.glob(os.path.join(tmpdir, "**/*.xml"), recursive=True)
        if not xml_files:
            logger.warning(f"No XML found in {filename}")
            return None

        xml_path = xml_files[0]
        rows = parse_pbs_xml(xml_path, int(year), int(month))
        logger.info(f"Extracted {len(rows):,} rows from {filename}")
        return rows

    except Exception as e:
        logger.error(f"Error processing {filename}: {e}")
        return None

    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def process_au(
    raw_files: List[str] = None, output_path: str = OUTPUT_FILE, mode: str = "full"
) -> pd.DataFrame:
    """
    Process Australian PBS XML data.

    Supports two modes:
    - full: Process all ZIP files in INPUT_DIR, write to output_path
    - incremental: Process specific raw_files (ZIP paths), return DataFrame
                   (dispatcher handles merging with existing data)

    Args:
        raw_files: List of specific ZIP files to process (incremental mode).
                   If None, processes all ZIP files in INPUT_DIR.
        output_path: Output CSV path. If None, skips writing.
        mode: "full" to write output, "incremental" to return DataFrame only.

    Returns:
        DataFrame containing processed data
    """
    logger.info(f"Starting {mode} mode processing")

    # Determine input files
    if raw_files:
        # Incremental mode: process specific files
        zip_files = raw_files
    else:
        # Full mode: find all ZIP files
        zip_files = sorted(glob.glob(os.path.join(INPUT_DIR, "*-xml-V3.zip")))

    if not zip_files:
        logger.error("No ZIP files found")
        print(f"[AU] No ZIP files found in {INPUT_DIR}")
        return pd.DataFrame()

    logger.info(f"Found {len(zip_files)} ZIP file(s) to process")

    # Process each ZIP file
    all_rows = []
    for zip_path in zip_files:
        rows = _process_zip_file(zip_path)
        if rows:
            all_rows.extend(rows)

    if not all_rows:
        logger.error("No data extracted from any ZIP files")
        print("[AU] No data extracted")
        return pd.DataFrame()

    # Create DataFrame
    df = pd.DataFrame(all_rows)

    # Ensure all output columns exist
    for col in OUTPUT_COLUMNS:
        if col not in df.columns:
            df[col] = None
    df = df[OUTPUT_COLUMNS]

    # Validate output
    try:
        validate_output(df, COUNTRY, min_rows=1)
    except ValueError as e:
        logger.error(f"Validation failed: {e}")
        return pd.DataFrame()

    # Write output (full mode only)
    if mode == "full" and output_path:
        write_output(df, output_path, COUNTRY, logger)

    logger.info(f"Processed {len(df):,} rows x {len(df.columns)} columns")
    print(f"[AU] Processed {len(df):,} rows x {len(df.columns)} columns")
    return df


if __name__ == "__main__":
    process_au()
