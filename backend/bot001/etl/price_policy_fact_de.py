#!/usr/bin/env python3
"""
ETL: 德国 (DE) BfArM Festbeträge 固定价格
RAW  → data/RAW_DATA/DE/{2024,2025,2026}/festbetraege*.pdf
OUT  → data/WASHED_DATA/002_DE.csv
来源 → www.bfarm.de

映射说明：
  - PDF 文本流提取：PZN 为锚点，向左回溯收集药名/价格/剂型/包装
  - 德国价格格式 (1.234,56) → 标准小数 (1234.56)
  - 每个 PDF 对应一个日期版本 (festbetraege-YYYYMMDD.pdf)
  - 多进程并行处理
  - 注意：需要 PyMuPDF (fitz)

Refactored to use shared utilities from etl.common.
Supports both full and incremental processing modes.
"""

import fitz  # PyMuPDF
import pandas as pd
import re
import os
import glob
from concurrent.futures import ProcessPoolExecutor
from typing import List, Optional, Tuple, Dict, Any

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

INPUT_DIRS = [
    os.path.join(BOT_DIR, "data", "RAW_DATA", "DE", "2024"),
    os.path.join(BOT_DIR, "data", "RAW_DATA", "DE", "2025"),
    os.path.join(BOT_DIR, "data", "RAW_DATA", "DE", "2026"),
]
OUTPUT_FILE = os.path.join(BOT_DIR, "data", "WASHED_DATA", "002_DE.csv")

# ─── Constants ────────────────────────────────────────────────────────────────
COUNTRY = "DE"
CURRENCY = "EUR"
SOURCE = "https://www.bfarm.de/DE/Arzneimittel/Arzneimittelinformationen/Festbetraege-und-Zuzahlungen/Festbetraege/Archiv/_node.html"
MAX_WORKERS = 4

# Deduplication keys for incremental mode (matches dispatcher.DEDUP_KEYS["DE"])
DEDUP_KEYS = ["DE_PZN", "Year", "Month"]

# Output column order
OUTPUT_COLUMNS = [
    'Country', 'Currency', 'Source', 'Year', 'Month', 'original_drug_name',
    'DE_generic_name_en', 'DE_PZN', 'DE_pack_size', 'DE_total_content',
    'DE_fixed_amount', 'DE_diff_amount', 'DE_pharmacy_sales_price',
    'DE_dosage_form', 'DE_fixed_amount_group', 'DE_level'
]

# ─── Regex Patterns ───────────────────────────────────────────────────────────
RE_PZN = re.compile(r'^\d{7,8}$')
# \d+ to match prices w/o thousand separators (e.g. 2800,33)
RE_PRICE = re.compile(r'^-?\d+(?:\.\d{3})*,\d{2}$')
RE_PACK = re.compile(r'^\d{1,5}$')
RE_DATE = re.compile(r'(\d{4})(\d{2})(\d{2})')
RE_PURE_NUM = re.compile(r'^\d+$')

UNITS_SET = {
    'MG', 'G', 'KG', 'ML', 'L', 'UG', 'MCG', 'I.E.', 'IE', 'UI', 'U', '%',
    'MG/ML', 'G/L', 'MMOL', 'MOL'
}
EXCEPTION_NEXT_WORDS = {'FU', 'FLUOROURACIL'}

# Known Darreichungsform codes (BfArM Anlage 2). Used for whitelist-only
# dosage binning so stray tokens like 'DE' or 'FR' never leak into this column.
DOSAGE_FORMS = {
    # Tablets / coated tablets
    'TAB', 'TABL', 'TABR', 'TBLM', 'TABMD', 'TABB', 'KTAB',
    'FTBL', 'FTA', 'RTBL', 'STBL', 'STABL', 'UTA', 'UTBL', 'DRT',
    # Capsules
    'KAP', 'KAPS', 'KAPR', 'KAPM', 'WKA', 'KPS', 'RKA', 'GRK', 'WKP',
    # Dragees / powders / granules / effervescent
    'DRA', 'DRG', 'PUD', 'PUL', 'PULV', 'PLVD', 'GRA', 'PLE',
    # Solutions / syrups / drops / concentrates
    'LSE', 'LSG', 'SAE', 'TRO', 'KON',
    # Injections / infusions / ampoules
    'INJ', 'INL', 'INS', 'IJL', 'IJLG', 'IJB', 'IJSU',
    'IFK', 'IFIJ', 'IFL', 'IFLG', 'ILO', 'ULG', 'IUP', 'AMP', 'FLK',
    # Topicals
    'CREM', 'SALB', 'GEL', 'PFLA',
    # Inhalation / nasal / eye / rectal
    'INHP', 'INHK', 'DA', 'NSPR', 'AUGT', 'SUPP',
    # Misc devices
    'EDNR', 'PEN',
}

# Valid Stufe codes (level).
LEVEL_CODES = {'1', '2', '3', '1A', '1B', '2A', '2B', '3A', '3B'}

# Page-1 title fragments distinguishing the two layouts.
L1_TITLE = 'sortiert nach Arzneimittelname'
L2_TITLE = 'sortiert nach Festbetragsgruppe'


# ─── Logger Setup ─────────────────────────────────────────────────────────────
logger = setup_logger(COUNTRY)


# ─── Layout Detection ────────────────────────────────────────────────────────
def detect_layout(doc: Any) -> str:
    """
    Identify whether the PDF uses Layout 1 or Layout 2 by reading the page-1
    title. Reliable because the title appears verbatim on every BfArM file
    and never mid-document.

    Returns:
        'L1' for 'sortiert nach Arzneimittelname' (one row per drug).
        'L2' for 'sortiert nach Festbetragsgruppe' (grouped subheaders).
        Defaults to 'L1' if neither title is found.
    """
    try:
        txt = doc[0].get_text("text")
    except Exception:
        return 'L1'
    if L2_TITLE in txt:
        return 'L2'
    if L1_TITLE in txt:
        return 'L1'
    return 'L1'


# Layout-specific header keyword maps. Each keyword is matched as a substring
# against header words (X < 120, which the rotation puts at visual top). The
# first matching column wins; 'DE_fixed_amount_group' must come before
# 'DE_fixed_amount' because 'Festbetragsgruppe' contains 'betrag'.
#
# Layout 2 owns an extra DE_wirkstoff column that Layout 1 does not have.
HEADER_KEYWORDS_L1 = {
    'DE_generic_name_en': ['Arzneimittelname'],
    'DE_active_amount': ['menge'],
    'DE_pack_size': ['größe'],
    'DE_PZN': ['PZN'],
    'DE_dosage_form': ['form'],
    'DE_fixed_amount_group': ['ruppe'],
    'DE_level': ['Stufe'],
    'DE_fixed_amount': ['betrag'],
    'DE_diff_amount': ['Diffe'],
    'DE_pharmacy_sales_price': ['Preis'],
}

HEADER_KEYWORDS_L2 = {
    'DE_generic_name_en': ['Arzneimittelname'],
    'DE_wirkstoff': ['Wirkstoff'],          # active ingredient column (L2 only)
    'DE_active_amount': ['menge'],
    'DE_pack_size': ['größe'],
    'DE_PZN': ['PZN'],
    'DE_dosage_form': ['form'],
    'DE_fixed_amount_group': ['ruppe'],
    'DE_level': ['Stufe'],
    'DE_fixed_amount': ['betrag'],
    'DE_diff_amount': ['Diffe'],
    'DE_pharmacy_sales_price': ['Preis'],
}


# ─── Helper Functions ─────────────────────────────────────────────────────────
def is_unit(token: str) -> bool:
    """
    Decide whether a token is a pharmaceutical unit of measure.

    Args:
        token: Single whitespace-delimited token from a drug name.

    Returns:
        True if the token looks like a unit (MG, ML, I.E., etc.).
    """
    t = token.upper()
    if t in UNITS_SET:
        return True
    if re.search(r'\d[A-Z%]+$', token):
        return True
    if any(u in t for u in ['MG', 'ML', 'I.E.']) and len(t) < 8:
        return True
    return False


def clean_name_tokens(tokens: List[str]) -> List[str]:
    """
    Strip leading numeric / price leak tokens and trailing level codes from a name token list.

    Args:
        tokens: Ordered tokens making up the raw drug name.

    Returns:
        Cleaned token list (may be empty).
    """
    if not tokens:
        return []
    # Safety net: strip any leading price-format tokens that leaked past boundary detection
    while tokens and RE_PRICE.match(tokens[0]):
        tokens.pop(0)
    if not tokens:
        return []
    while tokens:
        first = tokens[0]
        if RE_PURE_NUM.match(first):
            if len(tokens) > 1:
                next_t = tokens[1].upper()
                if is_unit(next_t) or next_t.startswith('-') or next_t in EXCEPTION_NEXT_WORDS:
                    break
                tokens.pop(0)
            else:
                tokens.pop(0)
        else:
            break
    while tokens:
        last = tokens[-1]
        if RE_PURE_NUM.match(last) and int(last) in [1, 2, 3]:
            tokens.pop(-1)
        else:
            break
    return tokens


def extract_total_content(tokens: List[str]) -> Optional[str]:
    """
    Extract total-content number from raw name tokens.

    BfArM drug names have two total_content patterns:
    1. Leading:  [total_content] [group_factor] BRAND STRENGTH
       e.g. '7000 0,4 VALACICLOVIR 1A PHA 1000MG' → 7000
    2. Trailing: BRAND STRENGTH [total_content]
       e.g. 'ACIC 200 5000' → 5000 (=25 pack of 200mg)

    Args:
        tokens: Raw drug name tokens (order preserved from PDF).

    Returns:
        The extracted total_content as a string, or None if not found.
    """
    # Pass 1: check leading tokens (most reliable)
    for token in tokens:
        if RE_PRICE.match(token):
            continue  # skip price-format leaks
        if RE_PURE_NUM.match(token):
            val = int(token)
            if val > 100:  # small numbers are group/level codes, not content
                return str(val)
            continue  # skip small leading numbers, keep looking
        break  # first non-numeric token → stop

    # Pass 2: check trailing token
    # Pattern: last token is pure int, and is a clean multiple of a preceding strength
    if len(tokens) >= 2 and RE_PURE_NUM.match(tokens[-1]):
        last_val = int(tokens[-1])
        if last_val > 100:
            # Look for a preceding strength number (with unit suffix like MG, I.E., etc.)
            RE_STRENGTH = re.compile(
                r'^(\d+(?:\.\d+)?)\s*(?:MG|G|MCG|UG|ML|I\.?E\.?|IE|UI|U|KG|MMOL|MOL)',
                re.IGNORECASE,
            )
            for t in tokens[:-1]:
                m = RE_STRENGTH.match(t)
                if m:
                    strength = float(m.group(1))
                    if strength > 0 and last_val > strength and last_val % strength == 0:
                        return str(last_val)
            # Even without confirmed strength match, a large trailing number (>500)
            # is very likely total_content rather than a name suffix
            if last_val >= 1000:
                return str(last_val)

    return None


def process_page_words_visual(
    page: Any,
    col_map: Dict[str, float],
    boundaries: Dict[str, Tuple[float, float]],
    last_group: Optional[str] = None,
    last_level: Optional[str] = None,
    layout: str = 'L1',
) -> Tuple[List[Dict[str, Any]], Optional[str], Optional[str]]:
    """
    Extract drug records from a single PDF page using a 2-D coordinate grid.

    Core logic:
     1. Reuse passed-in column centers (col_map) and strict per-column Y boundaries.
     2. Cluster data words (X > 120) into rows by X-axis proximity.
     3. Bin each word into the column whose boundary contains its Y coordinate.

    Args:
        page: fitz Page object.
        col_map: {column_name: center_y} discovered from the header row.
        boundaries: {column_name: (start_y, end_y)} strict column bounds.
        last_group: Carried-over Festbetragsgruppe from prior page.
        last_level: Carried-over Stufe from prior page.
        layout: 'L1' (sorted by Arzneimittelname, vertical group labels)
            or 'L2' (grouped by Festbetragsgruppe with subheader rows).

    Returns:
        Tuple (parsed_rows, active_group, active_level) — the rows plus the
        updated group/level carry-over state.
    """
    words = page.get_text("words")
    if not words:
        return [], last_group, last_level

    is_layout_2 = layout == 'L2'

    # 1. Layout-specific X filtering.
    #   - L1: data rows start around X=68 (first drug row carries the group
    #     label inline). Headers/titles live below X≈60.
    #   - L2: data rows start at X≈91. Subheader rows sit at X≈76 — between
    #     the title (X≤60) and the first drug row — and are handled below.
    if is_layout_2:
        data_words = [w for w in words if w[0] > 85]
        subheader_words = [w for w in words if 65 < w[0] < 85]
    else:
        data_words = [w for w in words if w[0] > 60]
        subheader_words = []

    active_group = last_group
    active_level = last_level

    # Layout-2 subheaders occur at most once per page (empirically verified
    # across the full corpus). Collect every token at the subheader X band,
    # split the Stufe value (falls in the Level column Y range) from the
    # group-name tokens, and join the rest in descending-Y reading order.
    # This captures wrapped multi-line group names like
    # "Acetylsalicylsäure und Kombinationen von ... , Gruppe 1" whose text
    # spans the entire row — far beyond the Festbetragsgruppe Y column —
    # so a Y-boundary-based heuristic would only recover the trailing words.
    if is_layout_2 and subheader_words:
        lvl_bounds = boundaries.get('DE_level', (10**9, 10**9))
        stufe_tokens: List[Tuple[float, str]] = []
        group_tokens: List[Tuple[float, str]] = []
        for w in subheader_words:
            text = w[4].strip()
            if not text:
                continue
            wy = (w[1] + w[3]) / 2
            if lvl_bounds[0] <= wy < lvl_bounds[1] and text in LEVEL_CODES:
                stufe_tokens.append((wy, text))
            else:
                group_tokens.append((wy, text))
        if group_tokens:
            group_tokens.sort(key=lambda p: p[0], reverse=True)
            active_group = " ".join(t for _, t in group_tokens).strip(" ,")
        if stufe_tokens:
            stufe_tokens.sort(key=lambda p: p[0], reverse=True)
            active_level = stufe_tokens[0][1]

    # 2. 基于 X-轴间距（同行聚类）来划分药品记录
    # Row-cluster directly from data_words. For L1 the group/Stufe tokens
    # live inline on every drug row and will be extracted per-row below.
    data_words.sort(key=lambda w: (w[0], w[1]))

    rows = []
    current_row = []
    last_x = None

    for w in data_words:
        x_avg = (w[0] + w[2]) / 2
        if last_x is None:
            current_row.append(w)
            last_x = x_avg
        elif abs(x_avg - last_x) < 5.0:
            # X 差距小于 5 point 视为同一水平线 (同一条记录)，因为不同行之间的距离大于 9
            current_row.append(w)
            last_x = (last_x * (len(current_row) - 1) + x_avg) / len(current_row)
        else:
            rows.append(current_row)
            current_row = [w]
            last_x = x_avg

    if current_row:
        rows.append(current_row)

    parsed_rows: List[Dict[str, Any]] = []

    # 4. 坐标落子组装
    stufe_bound = boundaries.get('DE_level', (0, 0))
    group_bound = boundaries.get('DE_fixed_amount_group', (0, 0))
    label_y_min = min(stufe_bound[0], group_bound[0])
    # Empirical drift: label tokens sometimes spill ~0.5-1pt past the strict
    # Festbetragsgruppe/Dosageform column midpoint (e.g. "Ginkgo" at 259.40
    # when boundary is 259.0). A 5pt upward buffer recovers these without
    # reaching dosage-form token row (typically Y≥296).
    label_y_max = max(stufe_bound[1], group_bound[1]) + 5.0
    # Narrow zone around the Stufe header center — any LEVEL_CODE that lands
    # here is the Stufe column value, not part of the label text.
    stufe_zone_max = stufe_bound[0] + (stufe_bound[1] - stufe_bound[0]) * 0.6

    # L1 only: long BfArM group labels wrap across 2-3 visual lines, and each
    # wrap-line sits at a slightly larger X (+~9pt) than the parent drug row.
    # Our 5pt row clusterer splits those wrap lines into separate rows with no
    # PZN — so per-row label extraction sees only the first line (e.g.
    # "Kombinationen von Angiotensin-II-Antagonisten mit") and drops the
    # trailing "Hydrochlorothiazid, Gruppe 1". Recover by gathering label-zone
    # tokens in the X window from the drug row's X up to the next drug row's
    # X (the wrap envelope).
    drug_row_xs: List[float] = []
    if not is_layout_2:
        for r in rows:
            if any(RE_PZN.match(w[4]) for w in r):
                drug_row_xs.append(sum((w[0] + w[2]) / 2 for w in r) / len(r))
        drug_row_xs.sort()

    for row in rows:
        if not is_layout_2:
            # Layout 1: group label + Stufe stamped near every drug row.
            # Build the wrap envelope [row_x, next_drug_x) so multi-line
            # labels are re-merged before extraction.
            row_x = sum((w[0] + w[2]) / 2 for w in row) / len(row)
            next_x = None
            for dx in drug_row_xs:
                if dx > row_x + 0.5:
                    next_x = dx
                    break
            # Wraps stop at +~18pt; header/footer strip lives at X≈561.58.
            # Cap both bounds so the last-row envelope never pulls footer text
            # ("Stand: 01.01.2024") into the label.
            wrap_budget = row_x + 20.0
            envelope_max = min(next_x, wrap_budget) if next_x is not None else wrap_budget
            envelope_max = min(envelope_max, 560.0)

            label_tokens: List[Tuple[float, float, str]] = []
            stufe_value: Optional[str] = None
            for w in data_words:
                wx = (w[0] + w[2]) / 2
                if not (row_x - 0.5 <= wx < envelope_max - 0.5):
                    continue
                wy = (w[1] + w[3]) / 2
                text = w[4].strip()
                if not text or not (label_y_min <= wy < label_y_max):
                    continue
                if wy < stufe_zone_max and text in LEVEL_CODES and stufe_value is None:
                    stufe_value = text  # own column — not part of the label
                    continue
                label_tokens.append((wx, wy, text))

            if stufe_value is not None:
                active_level = stufe_value

            if label_tokens:
                # Rotated frame reading order: each X bucket is one visual
                # line (parent line + wrap continuation lines sit at +9pt and
                # +18pt X). Within a line, descending Y = left-to-right.
                label_tokens.sort(key=lambda p: (p[0], -p[1]))
                joined = " ".join(t for _, _, t in label_tokens).strip(" ,")
                # Safety net for labels where the Stufe digit visually doubles
                # as the "Gruppe N" terminator (font metric ambiguity).
                if joined.endswith('Gruppe') and stufe_value is not None:
                    joined = f"{joined} {stufe_value}"
                if joined and len(joined) >= 3:
                    active_group = joined

        binned: Dict[str, List[str]] = {k: [] for k in col_map}
        for w in row:
            text = w[4]
            wy = (w[1] + w[3]) / 2
            # 找到落在哪个严格边界内
            target_col = None
            for col_id, (start, end) in boundaries.items():
                if start <= wy < end:
                    target_col = col_id
                    break
            if target_col:
                binned[target_col].append(text)

        # 校验：这必须是一条真实的药品记录（包含 PZN）
        pzns = binned.get('DE_PZN', [])
        valid_pzn = next((p for p in pzns if RE_PZN.match(p)), None)

        # Drift fallback: user-flagged case where a cell's Y coordinate strays
        # slightly past its column boundary on later pages. If the row has
        # exactly one PZN-shaped token anywhere, use it even if the primary
        # bin missed it.
        if not valid_pzn:
            all_pzns = [w[4] for w in row if RE_PZN.match(w[4])]
            if len(all_pzns) == 1:
                valid_pzn = all_pzns[0]

        if not valid_pzn:
            continue

        # 提取各个字段 (取符合正则逻辑的特定类型值)
        def get_matching(lst: List[str], regex: re.Pattern, num_only: bool = False) -> Optional[str]:
            """Return the first element in lst matching regex; optional digits-only fallback."""
            for t in lst:
                if regex.match(t):
                    return t
            if num_only:
                # Fallback, extract just digits if mixed
                for t in lst:
                    if t.isdigit():
                        return t
            return None

        fixed = get_matching(binned.get('DE_fixed_amount', []), RE_PRICE)
        sales = get_matching(binned.get('DE_pharmacy_sales_price', []), RE_PRICE)
        diff = get_matching(binned.get('DE_diff_amount', []), RE_PRICE)

        # pack_size sometimes has decimals? Usually 1-5 digits.
        pack = get_matching(binned.get('DE_pack_size', []), RE_PACK, num_only=True)

        # Dosage form: prefer exact whitelist match (DOSAGE_FORMS). Falls
        # back to the old heuristic (short uppercase alpha) so we don't
        # regress on rare forms missing from the set.
        dosage = None
        for t in binned.get('DE_dosage_form', []):
            t_stripped = t.strip().rstrip(',')
            if t_stripped in DOSAGE_FORMS:
                dosage = t_stripped
                break
        if dosage is None:
            for t in binned.get('DE_dosage_form', []):
                t_stripped = t.strip().rstrip(',')
                if (not RE_PRICE.match(t) and not RE_PZN.match(t) and not RE_PACK.match(t)
                        and 2 <= len(t_stripped) <= 6 and t_stripped.isalpha()
                        and t_stripped == t_stripped.upper()):
                    dosage = t_stripped
                    break

        # Name: combine DE_generic_name_en and DE_active_amount and clean.
        # Sometimes words are out of reading order (scraped in arbitrary
        # block order), so we sort by Y coordinate (left-to-right on the
        # rotated page). Exclude price-shaped tokens at the binning stage
        # rather than relying solely on clean_name_tokens — this also
        # keeps `original_drug_name` free of stray price leakage.
        name_cols = {'DE_generic_name_en', 'DE_active_amount'}
        name_words = []
        for w in row:
            wy = (w[1] + w[3]) / 2
            target_col = next((c for c, (s, e) in boundaries.items() if s <= wy < e), None)
            if target_col in name_cols and not RE_PRICE.match(w[4]):
                name_words.append(w)

        name_words.sort(key=lambda w: (w[1] + w[3]) / 2, reverse=True)

        raw_name: List[str] = []
        for w in name_words:
            if w[4] not in raw_name:  # Simple dedupe for overlapping text blocks
                raw_name.append(w[4])
        raw_name_original = " ".join(raw_name)  # Preserve before cleaning
        total_content = extract_total_content(list(raw_name))  # Extract before clean mutates
        cleaned_name = " ".join(clean_name_tokens(raw_name))

        if cleaned_name and "Arzneimittel" not in cleaned_name:
            parsed_rows.append({
                'original_drug_name': raw_name_original,
                'DE_generic_name_en': cleaned_name,
                'DE_PZN': valid_pzn,
                'DE_pack_size': pack,
                'DE_total_content': total_content,
                'DE_fixed_amount': fixed,
                'DE_pharmacy_sales_price': sales,
                'DE_diff_amount': diff,
                'DE_dosage_form': dosage,
                'DE_fixed_amount_group': active_group,
                'DE_level': active_level,
            })

    return parsed_rows, active_group, active_level


def process_single_pdf(pdf_path: str) -> List[Dict[str, Any]]:
    """
    Extract drug records from a single Festbeträge PDF.

    Dynamically detects per-page header layout and carries header state across
    pages that omit it.

    Args:
        pdf_path: Absolute path to a BfArM festbetraege*.pdf file.

    Returns:
        List of record dicts (one per drug row) across all pages. Empty on failure.
    """
    try:
        doc = fitz.open(pdf_path)
        all_rows: List[Dict[str, Any]] = []

        # Detect layout once from page-1 title. Reliable, and avoids the
        # brittle 'PZN_Y_start < 200' heuristic used before.
        layout = detect_layout(doc)

        current_col_map: Optional[Dict[str, float]] = None
        current_boundaries: Optional[Dict[str, Tuple[float, float]]] = None
        current_group: Optional[str] = None
        current_level: Optional[str] = None

        # Layout-specific header keyword maps live at module scope so they are
        # sharable across pages and easily unit-tested.
        keywords = HEADER_KEYWORDS_L2 if layout == 'L2' else HEADER_KEYWORDS_L1

        for page in doc:
            # 动态侦测当前页面的表头，如果没有则沿用上一页的 (避免缺表头页被跳过)
            words = page.get_text("words")
            if not words:
                continue

            # X filter window (80, 110) excludes two noise regions in the
            # rotated coord frame:
            #   - X < 80: page TITLE strip (contains "Festbetragsgruppe",
            #     "Wirkstoff" verbatim on Layout-2 pages).
            #   - X >= 110: data rows and Layout-2 group subheaders. On L2 the
            #     first subheader "1 5-Fluorouracil, Gruppe 1" sits at X=114,
            #     so its 'Gruppe' token would shadow the real
            #     'Festbetragsgruppe' column header at X=92.
            # All real column-header tokens in both layouts fall in [80, 110).
            header_words = [w for w in words if 80 < w[0] < 110]
            header_words.sort(key=lambda w: (w[1] + w[3]) / 2)
            col_centers: Dict[str, List[float]] = {}
            for w in header_words:
                text = w[4]
                y_center = (w[1] + w[3]) / 2
                for col_id, kws in keywords.items():
                    if any(k in text for k in kws):
                        # Disambiguation guards:
                        #  - 'Festbetragsgruppe' must NOT bind to DE_fixed_amount
                        #    (contains 'betrag').
                        #  - 'Wirkstoff-' (part of 'Wirkstoff-menge') must NOT
                        #    bind to DE_wirkstoff; only the bare 'Wirkstoff'
                        #    column header should.
                        if col_id == 'DE_fixed_amount' and 'gruppe' in text.lower():
                            continue
                        if col_id == 'DE_wirkstoff' and text.rstrip().endswith('-'):
                            continue
                        if col_id not in col_centers or abs(col_centers[col_id][0] - y_center) < 30:
                            col_centers.setdefault(col_id, []).append(y_center)
                        break

            if col_centers and len(col_centers) > 3:  # Reasonable confidence it's a header
                current_col_map = {col_id: sum(ys) / len(ys) for col_id, ys in col_centers.items()}
                sorted_cols = sorted(current_col_map.items(), key=lambda x: x[1])
                current_boundaries = {}
                for i in range(len(sorted_cols)):
                    col_name, center = sorted_cols[i]
                    start = 0 if i == 0 else (sorted_cols[i - 1][1] + center) / 2
                    end = 9999 if i == len(sorted_cols) - 1 else (center + sorted_cols[i + 1][1]) / 2
                    current_boundaries[col_name] = (start, end)

            if not current_col_map or not current_boundaries:
                continue  # Skip intro pages entirely if we haven't found any headers yet

            rows, current_group, current_level = process_page_words_visual(
                page, current_col_map, current_boundaries, current_group, current_level,
                layout=layout,
            )
            if rows:
                all_rows.extend(rows)

        doc.close()
        return all_rows
    except Exception as e:
        logger.error(f"[Error reading PDF] {os.path.basename(pdf_path)}: {e}")
    return []


def clean_price(val: Any) -> Optional[float]:
    """
    Convert a German-formatted price string (e.g. '1.234,56') to a float.

    Args:
        val: Raw price field, possibly NaN, None, or string.

    Returns:
        Float price, or None if parsing fails.
    """
    if pd.isna(val) or str(val) in ('None', 'nan', ''):
        return None
    s = str(val).replace('.', '').replace(',', '.')
    s = re.sub(r'[^\d.-]', '', s)
    try:
        return float(s)
    except (ValueError, TypeError):
        return None


def process_single_pdf_wrapper(pdf_path: str) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Thin wrapper around process_single_pdf for ProcessPoolExecutor.

    Args:
        pdf_path: Absolute path to a single PDF.

    Returns:
        Tuple of (pdf_path, extracted rows).
    """
    print(f"  Start: {os.path.basename(pdf_path)}", flush=True)
    rows = process_single_pdf(pdf_path)
    print(f"  Done:  {os.path.basename(pdf_path)} -> {len(rows)} rows", flush=True)
    return pdf_path, rows


def _discover_raw_files() -> List[str]:
    """
    Discover every DE Festbeträge PDF to process in full mode.

    Scans the canonical year subdirectories under RAW_DATA/DE/ and collects
    festbetraege*.pdf files only.

    Returns:
        Sorted list of absolute PDF paths.
    """
    all_pdfs: List[str] = []
    for d in INPUT_DIRS:
        if os.path.isdir(d):
            all_pdfs.extend(glob.glob(os.path.join(d, "festbetraege*.pdf")))
    return sorted(all_pdfs)


def _load_pdfs(pdf_paths: List[str]) -> pd.DataFrame:
    """
    Process the given PDFs in parallel and concatenate the results.

    Injects Country / Currency / Source / Year / Month, runs price cleanup,
    and enforces the standard output column order.

    Args:
        pdf_paths: List of absolute PDF paths.

    Returns:
        Concatenated DataFrame with standard DE output columns. Empty if none
        of the PDFs yielded usable data.
    """
    logger.info(f"Found {len(pdf_paths)} PDF files")

    # 使用进程池加速
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as executor:
        results = list(executor.map(process_single_pdf_wrapper, pdf_paths))

    all_dfs: List[pd.DataFrame] = []
    for pdf_path, all_rows in results:
        filename = os.path.basename(pdf_path)
        date_match = RE_DATE.search(filename)
        year = date_match.group(1) if date_match else ""
        month = date_match.group(2) if date_match else ""
        day = date_match.group(3) if date_match else "00"

        try:
            if not all_rows:
                logger.warning(f"  {filename}: no rows extracted")
                continue

            df = pd.DataFrame(all_rows)
            df['Country'] = COUNTRY
            df['Currency'] = CURRENCY
            df['Source'] = SOURCE
            df['Year'] = year
            df['Month'] = month
            # Transient sort key: two PDFs per month (YYYYMM01 and YYYYMM15)
            # both get tagged with the same (Year, Month). Keep the day so
            # the later snapshot wins during dedup.
            df['_src_day'] = int(day)

            # 价格清洗
            for col in ['DE_fixed_amount', 'DE_pharmacy_sales_price', 'DE_diff_amount']:
                if col in df.columns:
                    df[col] = df[col].apply(clean_price)

            # 补齐缺失列
            for col in OUTPUT_COLUMNS:
                if col not in df.columns:
                    df[col] = None
            df = df[OUTPUT_COLUMNS + ['_src_day']]

            all_dfs.append(df)
            logger.info(f"  {filename}: {len(df)} rows ({year}-{month}-{day})")

        except Exception as e:
            logger.error(f"  {filename}: {e}")

    if not all_dfs:
        return pd.DataFrame()

    merged = pd.concat(all_dfs, ignore_index=True)

    # Same (PZN, Year, Month) key appears in both the 1st-of-month and
    # 15th-of-month PDFs. Keep only the later snapshot; log how many
    # duplicates were collapsed so drift is visible in ETL logs.
    before = len(merged)
    merged = (
        merged.sort_values(['Year', 'Month', '_src_day'])
              .drop_duplicates(subset=DEDUP_KEYS, keep='last')
              .drop(columns=['_src_day'])
              .reset_index(drop=True)
    )
    collapsed = before - len(merged)
    if collapsed:
        logger.info(f"  Collapsed {collapsed:,} duplicate (PZN, Year, Month) rows to latest-day snapshot")

    return merged


def process_de(
    raw_files: Optional[List[str]] = None,
    output_path: Optional[str] = OUTPUT_FILE,
    mode: str = "full",
) -> pd.DataFrame:
    """
    Process German BfArM Festbeträge PDF data.

    Supports two modes:
    - full: Scan all festbetraege*.pdf under RAW_DATA/DE/{2024,2025,2026}, build
      the DataFrame, and (if output_path is truthy) write to CSV.
    - incremental: Process only the given raw_files and return the DataFrame
      without writing; the dispatcher handles the merge against existing output
      using DEDUP_KEYS.

    Args:
        raw_files: Specific PDF files to process. When provided, processes only
            those files regardless of mode.
        output_path: Output CSV path. Pass None to skip writing entirely
            (the dispatcher uses this to handle output itself).
        mode: "full" to write output to disk, "incremental" to only return
            the DataFrame.

    Returns:
        DataFrame with standard DE output columns. Empty DataFrame on failure.
    """
    logger.info(f"Starting {mode} mode processing")

    # Determine the PDF list
    if raw_files:
        pdf_paths = list(raw_files)
    else:
        pdf_paths = _discover_raw_files()

    if not pdf_paths:
        logger.error("No input PDF files found")
        return pd.DataFrame()

    merged = _load_pdfs(pdf_paths)

    if merged.empty:
        logger.error("No data to process")
        return pd.DataFrame()

    # Validate output
    try:
        validate_output(merged, COUNTRY, min_rows=1)
    except ValueError as e:
        logger.error(f"Validation failed: {e}")
        return pd.DataFrame()

    # Write output (full mode only, and only if a path was given)
    if mode == "full" and output_path:
        write_output(merged, output_path, COUNTRY, logger)

    logger.info(f"Processed {len(merged):,} rows x {len(merged.columns)} columns")
    return merged


if __name__ == "__main__":
    process_de()
