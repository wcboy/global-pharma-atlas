# TR — ilacfiyati.com scraper

Third-party mirror of Turkish public drug prices. Output is **RAW CSV** under `data/RAW_DATA/TR/`, similar in spirit to `scripts/auto_update/NHS_DrugTariff_Scraper` → `data/RAW_DATA/UK/`.

## Important limitations

1. **Cloudflare**: Unauthenticated `requests` / headless automation is often blocked (`Bir dakika lütfen…`). Prefer running **headed** once the browser profile is warm:

   ```bash
   cd scripts/auto_update/TR_IlacFiyati_Scraper
   pip install -r requirements.txt
   playwright install chromium
   HEADLESS=0 python3 scraper.py --max-pages 1 --max-details 3
   ```

2. **No official history on site**: Detail pages show **current** SGK/retail calculation. To build a time series, keep **dated** CSV snapshots (filename already uses `YYYYMMDD`) like the UK `tariff-*.csv` pattern.

3. **Rate & terms**: Crawl gently (`--detail-delay`, default ~1.2s). Respect site terms and robots; this tool is for research / graduation datasets only.

## CLI

| Flag | Meaning |
|------|--------|
| `--max-pages N` | Only first N listing pages (`?pg=1…N`) |
| `--max-details M` | Stop after M products (smoke test) |
| `--out PATH` | Custom CSV path |
| `--list-delay` / `--detail-delay` | Seconds between requests |

## ETL alignment (BOT001)

Downstream `etl/dispatcher.py` does not yet map a TR module. When you add `price_policy_fact_tr.py`, follow the same column style as `002_UK.csv`: `Country`, `Currency`, `Source`, plus country-specific price columns (here `TR_*_try`).

## Fields captured (detail → English columns)

Common: `Country`, `Currency`, `Source`, `Year`, `Month` (Year/Month = scrape date), `original_drug_name` (breadcrumb), `slug`, `detail_url`.

From **İlaç Bilgileri**-style tables / lists (and SGK calculator fallbacks for prices when labels differ):

| English column | Turkish source (examples) |
|----------------|---------------------------|
| `drug_status` | İLAÇ DURUMU |
| `sgk_payment_status` | SGK Ödeme Durumu |
| `drug_price_try` | İLAÇ FİYATI; fallback Perakende Satış Fiyatı |
| `public_price_try` | KAMU FİYATI; fallback Kamu Fiyatı |
| `public_reimbursed_amount_try` | KAMU ÖDENEN |
| `public_discount_pct` | KAMU İSKONTOSU |
| `manufacturing_origin` | MENŞEİ |
| `manufacturer_name` | FİRMA ADI (or firm link text) |
| `prescription_category` | REÇETE |
| `package_amount` | AMBALAJ MİKTARI |
| `dosage_form` | FORMU |
| `administration_route` | UYGULAMA YOLU |
| `shelf_life` | RAF ÖMRÜ |
| `storage_conditions` | SAKLAMA KOŞULLARI |
| `special_information` | ÖZEL BİLGİLER |
| `barcode` | BARKOD |
| `active_ingredient` | ETKİN MADDE |
| `atc_code` | ATC KODU |
| `nfc_code` | NFC KODU |
| `sgk_equivalent_code` | SGK EŞDEĞER KODU |
| `sgk_active_ingredient_code` | SGK ETKİN MADDE KODU |
| `sgk_public_reference_no` | SGK KAMU NO |

`scraper.py` clicks **İlaç Bilgileri** and **SGK Ödeme Durumu** tabs before parsing. Extend with more tabs if you need SUT paragraphs.

## Washed output

`python3 etl/dispatcher.py TR_ILACFIYATI` → `data/WASHED_DATA/002_TR.csv` (same column order; `DEDUP_KEYS`: slug + Year + Month).
