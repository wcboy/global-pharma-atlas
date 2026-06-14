"""Parse ilacfiyati.com list + detail HTML / visible text."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from config import SLUG_BLOCKLIST

# href="/ilaclar/some-product-slug" (regex fallback / tests)
ILACLAR_HREF = re.compile(
    r'href=["\'](/ilaclar/[a-z0-9][a-z0-9\-]*)["\']',
    re.IGNORECASE,
)

# Parent containers that look like ads / sponsored blocks (substring match on class+id)
_AD_CONTAINER_MARKERS: tuple[str, ...] = (
    "reklam",
    "sponsor",
    "advertisement",
    "adsense",
    "doubleclick",
    "taboola",
    "outbrain",
    "google-ads",
    "ad-slot",
    "adslot",
    "dfp-ad",
    "sponsored",
    "promo-box",
    "banner-ad",
    "reklam-alani",
    "sticky-ad",
)


def _href_to_ilaclar_slug(href: str) -> str | None:
    if not href or not isinstance(href, str):
        return None
    path = href.strip().split("#")[0].split("?")[0]
    if path.lower().startswith("http"):
        path = urlparse(path).path
    m = re.match(r"/ilaclar/([a-z0-9][a-z0-9\-]*)$", path, re.IGNORECASE)
    if not m:
        return None
    slug = m.group(1).lower()
    if not slug or slug in SLUG_BLOCKLIST:
        return None
    return slug


def _anchor_in_ad_container(tag) -> bool:
    for anc in tag.parents:
        if getattr(anc, "name", None) in (None, "[document]"):
            break
        parts: list[str] = []
        cls = anc.get("class")
        if isinstance(cls, list):
            parts.extend(cls)
        elif isinstance(cls, str):
            parts.append(cls)
        cid = anc.get("id") or ""
        blob = " ".join(parts) + " " + cid
        b = blob.lower()
        if any(m in b for m in _AD_CONTAINER_MARKERS):
            return True
    return False

# Detail page: calculator lines "Label ₺12,34"
TL_LINE = re.compile(
    r"^(?P<label>.+?)\s*₺\s*(?P<num>\d+(?:\.\d{3})*(?:,\d+)?|\d+(?:,\d+)?)\s*$"
)

# Turkish letters → ASCII for stable label keys (İ/ı, ş, ğ, …)
_TR_ASCII = str.maketrans(
    "İıŞşĞğÜüÖöÇçÂâÊêÎîÔôÛû",
    "IiSsGgUuOoCcAaEeIiOoUu",
)


def norm_tr_label(s: str) -> str:
    """Normalize Turkish field labels for dictionary lookup."""
    if not s:
        return ""
    s = (s or "").strip().translate(_TR_ASCII)
    s = "".join(
        c
        for c in unicodedata.normalize("NFKD", s)
        if unicodedata.category(c) != "Mn"
    )
    s = s.upper()
    s = re.sub(r"\s+", " ", s).strip()
    return s


# Normalized Turkish label (ASCII upper, collapsed spaces) → English column
NORM_LABEL_TO_COLUMN: dict[str, str] = {
    "ILAC DURUMU": "drug_status",
    "SGK ODEME DURUMU": "sgk_payment_status",
    "ILAC FIYATI": "drug_price_try",
    "KAMU FIYATI": "public_price_try",
    "KAMU ODENEN": "public_reimbursed_amount_try",
    "KAMU ISKONTOSU": "public_discount_pct",
    "MENSEI": "manufacturing_origin",
    "FIRMA ADI": "manufacturer_name",
    "RECETE": "prescription_category",
    "AMBALAJ MIKTARI": "package_amount",
    "FORMU": "dosage_form",
    "UYGULAMA YOLU": "administration_route",
    "RAF OMRU": "shelf_life",
    "SAKLAMA KOSULLARI": "storage_conditions",
    "OZEL BILGILER": "special_information",
    "BARKOD": "barcode",
    "ETKIN MADDE": "active_ingredient",
    "ATC KODU": "atc_code",
    "NFC KODU": "nfc_code",
    "SGK ESDEGER KODU": "sgk_equivalent_code",
    "SGK ETKIN MADDE KODU": "sgk_active_ingredient_code",
    "SGK KAMU NO": "sgk_public_reference_no",
}

# Calculator block (visible text) → same English columns when İlaç Bilgileri table missing
CALC_PREFIX_FALLBACK: list[tuple[str, str]] = [
    ("PERAKENDE SATIS FIYATI", "drug_price_try"),
    ("KAMU FIYATI", "public_price_try"),
    ("KAMU ODENEN", "public_reimbursed_amount_try"),
]


def parse_try_amount(s: str) -> str:
    """Normalize Turkish-formatted amount to plain decimal string (dot)."""
    s = (s or "").strip().replace(" ", "").upper().replace("TL", "").replace("₺", "")
    if not s:
        return ""
    if "," in s:
        whole, frac = s.rsplit(",", 1)
        whole = whole.replace(".", "")
        return f"{whole}.{frac}"
    return s.replace(".", "")


def parse_percent(s: str) -> str:
    """Keep discount text like '28.00%' without mis-parsing dot decimals as thousands."""
    s = (s or "").strip()
    if not s:
        return ""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", s)
    if m:
        return m.group(0).replace(" ", "")
    return s


def clean_cell_value(column: str, raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        return ""
    if column in {
        "drug_price_try",
        "public_price_try",
        "public_reimbursed_amount_try",
    }:
        return parse_try_amount(raw)
    if column == "public_discount_pct":
        if "%" in raw:
            return parse_percent(raw)
        return raw
    return raw


def extract_ilaclar_slugs_from_html(html: str) -> list[str]:
    """
    Collect unique product slugs from listing HTML.

    Prefer DOM parsing and skip links inside obvious ad/sponsor containers.
    Falls back to regex scan if BeautifulSoup finds no links (edge-case HTML).
    """
    seen: set[str] = set()
    out: list[str] = []
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        if _anchor_in_ad_container(a):
            continue
        slug = _href_to_ilaclar_slug(a["href"])
        if not slug or slug in seen:
            continue
        seen.add(slug)
        out.append(slug)
    if out:
        return out
    for m in ILACLAR_HREF.finditer(html):
        path = m.group(1).strip("/")
        parts = path.split("/")
        if len(parts) < 2:
            continue
        slug = parts[-1].lower()
        if not slug or slug in SLUG_BLOCKLIST:
            continue
        if slug in seen:
            continue
        seen.add(slug)
        out.append(slug)
    return out


def row_looks_like_drug_detail(row: dict[str, Any]) -> bool:
    """True if parsed row has enough signal to be a real product page (not ad / error shell)."""
    if row.get("original_drug_name") and str(row["original_drug_name"]).strip():
        return True
    if row.get("barcode") and str(row["barcode"]).strip():
        return True
    if row.get("active_ingredient") and str(row["active_ingredient"]).strip():
        return True
    for k in ("drug_price_try", "public_price_try", "atc_code"):
        if row.get(k) and str(row[k]).strip():
            return True
    return False


def extract_price_map_from_text(body_text: str) -> dict[str, str]:
    """Label → normalized TRY amount string (from SGK calculator strip)."""
    result: dict[str, str] = {}
    for line in body_text.splitlines():
        line = line.strip()
        if "₺" not in line:
            continue
        m = TL_LINE.match(line)
        if not m:
            continue
        label = norm_tr_label(m.group("label").strip())
        result[label] = parse_try_amount(m.group("num"))
    return result


def _iter_table_pairs(soup: BeautifulSoup):
    for table in soup.find_all("table"):
        for tr in table.find_all("tr"):
            cells = tr.find_all(["td", "th"])
            if len(cells) < 2:
                continue
            label = cells[0].get_text(" ", strip=True)
            value = cells[1].get_text(" ", strip=True)
            if label:
                yield label, value


def _iter_dl_pairs(soup: BeautifulSoup):
    for dl in soup.find_all("dl"):
        for dt in dl.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            if dd:
                lab = dt.get_text(" ", strip=True)
                val = dd.get_text(" ", strip=True)
                if lab:
                    yield lab, val


def extract_labeled_product_fields(html: str) -> dict[str, str]:
    """
    Map Turkish İlaç Bilgileri (and similar) label/value rows to English column names.
    """
    soup = BeautifulSoup(html, "html.parser")
    out: dict[str, str] = {}
    for label, value in (*_iter_table_pairs(soup), *_iter_dl_pairs(soup)):
        nk = norm_tr_label(label)
        col = NORM_LABEL_TO_COLUMN.get(nk)
        if not col:
            for canon, c in NORM_LABEL_TO_COLUMN.items():
                if nk == canon or nk.startswith(canon + ":") or nk.startswith(canon + " "):
                    col = c
                    break
        if not col:
            continue
        cleaned = clean_cell_value(col, value)
        if cleaned and (col not in out or len(cleaned) > len(out[col])):
            out[col] = cleaned
    return out


def _apply_calculator_fallbacks(
    price_map_norm: dict[str, str], row: dict[str, str]
) -> None:
    for prefix, col in CALC_PREFIX_FALLBACK:
        for k, v in price_map_norm.items():
            if k.startswith(prefix) and v:
                if not row.get(col):
                    row[col] = v
                break


def extract_breadcrumb_last(html: str) -> str:
    """Last breadcrumb item is usually the official product display name."""
    soup = BeautifulSoup(html, "html.parser")
    nav = soup.find("nav", attrs={"aria-label": "breadcrumb"})
    if not nav:
        nav = soup.find("nav", class_=re.compile("breadcrumb", re.I))
    if not nav:
        return ""
    items = nav.find_all("li")
    if not items:
        links = nav.find_all("a")
        if links:
            return links[-1].get_text(" ", strip=True)
        return ""
    return items[-1].get_text(" ", strip=True)


def extract_detail(
    html: str,
    detail_url: str,
    *,
    extra_text: str | None = None,
    scrape_dt: datetime | None = None,
) -> dict[str, Any]:
    """
    One RAW / washed-ready row: English columns + Country/Currency/Source/Year/Month.

    scrape_dt: used for Year and Month (scrape calendar date).
    """
    text_source = extra_text if extra_text is not None else BeautifulSoup(html, "html.parser").get_text(
        "\n", strip=True
    )
    price_map_raw = extract_price_map_from_text(text_source)
    price_map_norm = {norm_tr_label(k): v for k, v in price_map_raw.items()}

    labeled = extract_labeled_product_fields(html)

    product_name = extract_breadcrumb_last(html)
    parsed = urlparse(detail_url)
    slug = parsed.path.rstrip("/").split("/")[-1]

    if not labeled.get("manufacturer_name"):
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.find_all("a", href=True):
            t = a.get_text(" ", strip=True)
            if "Firmasının" in t or "/ilacfirmalari/" in (a.get("href") or "").lower():
                labeled["manufacturer_name"] = t.lstrip("🏭").strip()
                break

    dt = scrape_dt or datetime.now()
    row: dict[str, Any] = {
        "Country": "TR",
        "Currency": "TRY",
        "Source": detail_url,
        "Year": dt.year,
        "Month": dt.month,
        "original_drug_name": product_name,
        "slug": slug,
        "detail_url": detail_url,
    }

    # Domain-specific columns (empty default)
    for col in NORM_LABEL_TO_COLUMN.values():
        row[col] = labeled.get(col, "")

    _apply_calculator_fallbacks(price_map_norm, row)

    for col in DETAIL_OUTPUT_COLUMNS:
        if col not in row:
            row[col] = ""
    return {k: row[k] for k in DETAIL_OUTPUT_COLUMNS}


# Stable CSV column order (RAW and washed)
DETAIL_OUTPUT_COLUMNS: list[str] = [
    "Country",
    "Currency",
    "Source",
    "Year",
    "Month",
    "original_drug_name",
    "drug_status",
    "sgk_payment_status",
    "drug_price_try",
    "public_price_try",
    "public_reimbursed_amount_try",
    "public_discount_pct",
    "manufacturing_origin",
    "manufacturer_name",
    "prescription_category",
    "package_amount",
    "dosage_form",
    "administration_route",
    "shelf_life",
    "storage_conditions",
    "special_information",
    "barcode",
    "active_ingredient",
    "atc_code",
    "nfc_code",
    "sgk_equivalent_code",
    "sgk_active_ingredient_code",
    "sgk_public_reference_no",
    "slug",
    "detail_url",
]
