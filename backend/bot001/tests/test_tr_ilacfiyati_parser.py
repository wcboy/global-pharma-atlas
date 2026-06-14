"""Unit tests for TR ilacfiyati parser (no network)."""

import sys
from datetime import datetime
from pathlib import Path

SCRAPER_DIR = Path(__file__).resolve().parent.parent / "scripts" / "auto_update" / "TR_IlacFiyati_Scraper"
sys.path.insert(0, str(SCRAPER_DIR))

from parser import (  # noqa: E402
    DETAIL_OUTPUT_COLUMNS,
    extract_breadcrumb_last,
    extract_detail,
    extract_ilaclar_slugs_from_html,
    extract_labeled_product_fields,
    extract_price_map_from_text,
    norm_tr_label,
    parse_try_amount,
)


def test_parse_try_amount() -> None:
    assert parse_try_amount("448,25 TL") == "448.25"
    assert parse_try_amount("1.234,56") == "1234.56"


def test_norm_tr_label() -> None:
    assert norm_tr_label("İLAÇ DURUMU") == "ILAC DURUMU"
    assert norm_tr_label("SGK Ödeme Durumu") == "SGK ODEME DURUMU"
    assert norm_tr_label("KAMU İSKONTOSU") == "KAMU ISKONTOSU"


def test_extract_ilaclar_slugs_from_html() -> None:
    html = """
    <a href="/ilaclar/gaviscon-500-mg-200-ml-likit">G</a>
    <a href="/ilaclar/zovirax-5-krem-2-gr">Z</a>
    """
    slugs = extract_ilaclar_slugs_from_html(html)
    assert slugs == ["gaviscon-500-mg-200-ml-likit", "zovirax-5-krem-2-gr"]


def test_extract_labeled_product_fields_table() -> None:
    html = """
    <table>
      <tr><td>İLAÇ DURUMU</td><td>AKTİF</td></tr>
      <tr><td>BARKOD</td><td>8690570700039</td></tr>
      <tr><td>ATC KODU</td><td>A02BX13</td></tr>
      <tr><td>KAMU İSKONTOSU</td><td>28.00%</td></tr>
    </table>
    """
    fields = extract_labeled_product_fields(html)
    assert fields["drug_status"] == "AKTİF"
    assert fields["barcode"] == "8690570700039"
    assert fields["atc_code"] == "A02BX13"
    assert fields["public_discount_pct"] == "28.00%"


def test_extract_price_map_calculator() -> None:
    text = "Noise\nPerakende Satış Fiyatı ₺448,25\nKamu Fiyatı ₺322,74\n"
    m = extract_price_map_from_text(text)
    assert m["PERAKENDE SATIS FIYATI"] == "448.25"
    assert m["KAMU FIYATI"] == "322.74"


def test_extract_breadcrumb_last() -> None:
    html = """
    <nav aria-label="breadcrumb"><ol>
      <li><a href="/ilaclar">İlaçlar</a></li>
      <li>GAVISCON 500 ML</li>
    </ol></nav>
    """
    assert extract_breadcrumb_last(html) == "GAVISCON 500 ML"


def test_extract_detail_row_shape_and_fallback_prices() -> None:
    html = """
    <html><body>
    <nav aria-label="breadcrumb"><ul><li><a href="/ilaclar">İlaçlar</a></li>
    <li>GAVISCON</li></ul></nav>
    </body></html>
    """
    body = "Perakende Satış Fiyatı ₺10,00\nKamu Fiyatı ₺8,00\nKamu Ödenen ₺5,00\n"
    url = "https://ilacfiyati.com/ilaclar/gaviscon-500-mg-200-ml-likit"
    dt = datetime(2026, 4, 15, 12, 0, 0)
    row = extract_detail(html, url, extra_text=body, scrape_dt=dt)
    assert list(row.keys()) == DETAIL_OUTPUT_COLUMNS
    assert row["Year"] == 2026
    assert row["Month"] == 4
    assert row["slug"] == "gaviscon-500-mg-200-ml-likit"
    assert row["drug_price_try"] == "10.00"
    assert row["public_price_try"] == "8.00"
    assert row["public_reimbursed_amount_try"] == "5.00"
