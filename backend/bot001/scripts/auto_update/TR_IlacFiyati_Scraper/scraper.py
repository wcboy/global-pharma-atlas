#!/usr/bin/env python3
"""
Crawl https://ilacfiyati.com/ilaclar?pg=N and each product detail page; write RAW CSV.

Cloudflare: headless Chromium is often blocked. Run on your Mac with:
  HEADLESS=0 python3 scraper.py --max-pages 2 --max-details 5

For a full national crawl, omit --max-details and use a long window; archive each CSV
with the dated filename (like NHS UK) to build your own price history — the site
does not expose historical price series.

Resume: default detail crawl appends each row immediately (flush+fsync). Re-run with the
same --out path to skip slugs already in the CSV. Use --fresh to start a new file.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import random
import sys
from typing import Any
import time
from datetime import datetime
from pathlib import Path

# Local imports (same pattern as NHS_DrugTariff_Scraper)
sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import (  # noqa: E402
    DEFAULT_DETAIL_DELAY,
    DEFAULT_DETAIL_DELAY_MAX,
    DEFAULT_DETAIL_DELAY_MIN,
    DEFAULT_LIST_DELAY,
    DEFAULT_LIST_DELAY_MAX,
    DEFAULT_LIST_DELAY_MIN,
    LIST_URL_TEMPLATE,
    LOG_DIR,
    OUTPUT_DIR,
    SITE_ORIGIN,
    CSV_FILENAME_TEMPLATE,
    USER_AGENT,
)
from parser import (  # noqa: E402
    DETAIL_OUTPUT_COLUMNS,
    extract_detail,
    extract_ilaclar_slugs_from_html,
    row_looks_like_drug_detail,
)


def setup_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"tr_ilacfiyati_{datetime.now():%Y%m%d_%H%M%S}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8"), logging.StreamHandler()],
    )


def _safe_content(page) -> str:
    """page.content() with retry on the transient 'page is navigating' race."""
    try:
        return page.content()
    except Exception as exc:
        if "page is navigating" in str(exc).lower() or "navigation" in str(exc).lower():
            time.sleep(2.0)
            return page.content()
        raise


def _safe_goto(page, url: str, timeout: int = 120_000) -> None:
    """page.goto with fallback to location.href when CF blocks CDP-driven nav."""
    if page.url == url:
        return
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    except Exception as exc:
        if "ERR_BLOCKED_BY_RESPONSE" not in str(exc) and "ERR_ABORTED" not in str(exc):
            raise
        logging.warning("goto blocked (%s) — falling back to location.href", url)
        import json as _j
        page.evaluate(f"() => {{ window.location.href = {_j.dumps(url)}; }}")
        try:
            page.wait_for_load_state("domcontentloaded", timeout=timeout)
        except Exception as e2:
            logging.warning("location.href wait: %s", e2)


def _load_listing_checkpoint(path: Path) -> tuple[list[str], int]:
    """Read checkpoint JSONL → (ordered_slugs, last_completed_page). Missing/empty → ([], 0)."""
    if not path.is_file() or path.stat().st_size == 0:
        return [], 0
    seen: set[str] = set()
    ordered: list[str] = []
    last_pg = 0
    with path.open("r", encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                rec = json.loads(ln)
            except json.JSONDecodeError:
                continue
            pg = int(rec.get("pg", 0))
            for s in rec.get("slugs", []):
                if s and s not in seen:
                    seen.add(s)
                    ordered.append(s)
            if pg > last_pg:
                last_pg = pg
    return ordered, last_pg


def _append_listing_checkpoint(path: Path, pg: int, slugs: list[str]) -> None:
    """Append one page record with flush+fsync — survives kill -9.

    If the file's last byte isn't a newline (a previous write was killed mid-line),
    prepend a newline so the partial line stays isolated and gets skipped by the
    JSONDecodeError branch in _load_listing_checkpoint, instead of merging with
    this record.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_leading_nl = False
    if path.is_file() and path.stat().st_size > 0:
        with path.open("rb") as f:
            f.seek(-1, os.SEEK_END)
            needs_leading_nl = f.read(1) != b"\n"
    with path.open("a", encoding="utf-8") as f:
        if needs_leading_nl:
            f.write("\n")
        f.write(json.dumps({"pg": pg, "slugs": slugs}, ensure_ascii=False) + "\n")
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass


def _list_sleep_seconds(
    *,
    list_random: bool,
    list_delay: float,
    list_min: float,
    list_max: float,
) -> float:
    if list_random:
        lo, hi = min(list_min, list_max), max(list_min, list_max)
        return random.uniform(lo, hi)
    return list_delay


def iter_listing_slugs(
    page,
    max_pages: int | None,
    list_delay: float,
    checkpoint_path: Path | None = None,
    *,
    list_random: bool = False,
    list_min: float = DEFAULT_LIST_DELAY_MIN,
    list_max: float = DEFAULT_LIST_DELAY_MAX,
) -> list[str]:
    """Open each listing page and return ordered unique slugs.

    With checkpoint_path, every successfully listed page is appended to disk. On
    re-entry, resumes from last_completed_page + 1; previously-seen slugs are kept.
    With list_random=True, sleep is uniform(list_min, list_max) per page (jitter
    helps evade CF rate-limiting fingerprints); otherwise constant list_delay.
    """
    seen: set[str] = set()
    ordered: list[str] = []
    start_pg = 1
    if checkpoint_path and checkpoint_path.is_file():
        ordered, last_pg = _load_listing_checkpoint(checkpoint_path)
        seen = set(ordered)
        if ordered:
            start_pg = last_pg + 1
            logging.info(
                "Resume listing: loaded %s slugs from %s; continuing from pg %s",
                len(ordered), checkpoint_path, start_pg,
            )
    pg = start_pg
    while True:
        if max_pages is not None and pg > max_pages:
            break
        url = LIST_URL_TEMPLATE.format(page=pg)
        logging.info("Listing %s", url)
        _safe_goto(page, url)
        try:
            page.wait_for_selector("nav[aria-label=breadcrumb], a[href^='/ilaclar/']", timeout=90_000)
        except Exception as exc:
            logging.warning("Listing wait: %s", exc)
        sleep_s = _list_sleep_seconds(
            list_random=list_random, list_delay=list_delay,
            list_min=list_min, list_max=list_max,
        )
        time.sleep(sleep_s)
        html = _safe_content(page)
        slugs = extract_ilaclar_slugs_from_html(html)
        if not slugs:
            logging.info("No slugs on page %s — stop.", pg)
            break
        new_slugs: list[str] = []
        for s in slugs:
            if s not in seen:
                seen.add(s)
                ordered.append(s)
                new_slugs.append(s)
        if checkpoint_path is not None:
            _append_listing_checkpoint(checkpoint_path, pg, new_slugs)
        logging.info("Page %s: %s slugs (%s new)", pg, len(slugs), len(new_slugs))
        if len(new_slugs) == 0:
            break
        pg += 1
    return ordered


def _is_cloudflare_challenge(body_text: str, html: str) -> bool:
    t = body_text or ""
    low = t.lower()
    h = (html or "").lower()
    if "güvenlik doğrulaması" in t or "security verification" in low:
        return True
    if "just a moment" in low or "checking your browser" in low:
        return True
    if "bir dakika" in low and "lütfen" in low:
        return True
    if "cf-turnstile" in h and ("challenge" in h or "turnstile" in h):
        return True
    return False


def _detail_sleep_seconds(
    *,
    detail_random: bool,
    detail_delay: float,
    detail_min: float,
    detail_max: float,
) -> float:
    if detail_random:
        lo, hi = min(detail_min, detail_max), max(detail_min, detail_max)
        return random.uniform(lo, hi)
    return detail_delay


def load_completed_slugs_from_csv(path: Path) -> set[str]:
    """Slugs already present in a partial or complete output CSV (for resume)."""
    if not path.is_file() or path.stat().st_size == 0:
        return set()
    done: set[str] = set()
    for enc in ("utf-8-sig", "utf-8"):
        try:
            with path.open(newline="", encoding=enc) as f:
                reader = csv.DictReader(f)
                if not reader.fieldnames:
                    return set()
                key = "slug" if "slug" in reader.fieldnames else None
                if not key:
                    return set()
                for row in reader:
                    s = (row.get(key) or "").strip().lower()
                    if s:
                        done.add(s)
            return done
        except UnicodeDecodeError:
            continue
    return set()


def load_all_rows_from_csv(path: Path) -> list[dict[str, Any]]:
    """Full row list for merging when using --no-incremental with resume."""
    if not path.is_file() or path.stat().st_size == 0:
        return []
    fieldnames = list(DETAIL_OUTPUT_COLUMNS)
    rows: list[dict[str, Any]] = []
    for enc in ("utf-8-sig", "utf-8"):
        try:
            with path.open(newline="", encoding=enc) as f:
                reader = csv.DictReader(f)
                if not reader.fieldnames:
                    return []
                for row in reader:
                    rows.append({k: (row.get(k) if row.get(k) is not None else "") for k in fieldnames})
            return rows
        except UnicodeDecodeError:
            continue
    return []


def append_detail_row_csv(path: Path, row: dict[str, Any], fieldnames: list[str]) -> None:
    """Append one detail row; create file with header if missing. Flush + fsync after each row."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.is_file() or path.stat().st_size == 0
    mode = "w" if new_file else "a"
    encoding = "utf-8-sig" if new_file else "utf-8"
    with path.open(mode, newline="", encoding=encoding) as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        if new_file:
            writer.writeheader()
        writer.writerow(row)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass


def _open_detail_tabs(page) -> None:
    """Load tab panels that hold İlaç Bilgileri / SGK payment fields."""
    for tab_name in ("İlaç Bilgileri", "SGK Ödeme Durumu"):
        try:
            loc = page.get_by_role("tab", name=tab_name)
            if loc.count() == 0:
                continue
            loc.first.click(timeout=12_000)
            page.wait_for_timeout(600)
        except Exception as exc:
            logging.debug("Tab %s: %s", tab_name, exc)


def scrape_details(
    page,
    slugs: list[str],
    *,
    max_details: int | None,
    detail_delay: float,
    detail_random: bool,
    detail_min: float,
    detail_max: float,
    scrape_dt: datetime,
    csv_path: Path | None,
    incremental: bool,
    rows_buffer: list[dict[str, Any]] | None,
    cf_abort_threshold: int = 5,
) -> int:
    """
    Crawl detail pages. When incremental=True and csv_path is set, each successful row
    is appended immediately (crash-safe resume via load_completed_slugs_from_csv).
    When incremental=False, append each row to rows_buffer for a final write_csv in main.
    Returns number of successfully parsed product rows this run.
    """
    fieldnames = list(DETAIL_OUTPUT_COLUMNS)
    written = 0
    cf_streak = 0
    for i, slug in enumerate(slugs):
        if max_details is not None and i >= max_details:
            break
        url = f"{SITE_ORIGIN}/ilaclar/{slug}"
        logging.info("Detail [%s/%s] %s", i + 1, len(slugs), url)
        _safe_goto(page, url)
        try:
            page.wait_for_selector("nav[aria-label=breadcrumb], :text(\"BARKOD\")", timeout=90_000)
        except Exception:
            try:
                page.wait_for_selector("text=Perakende Satış Fiyatı", timeout=30_000)
            except Exception as exc:
                logging.warning("Detail wait: %s — %s", url, exc)

        html = _safe_content(page)
        body_text = page.inner_text("body")
        if _is_cloudflare_challenge(body_text, html):
            backoff = random.uniform(8.0, 16.0)
            logging.warning("Cloudflare-style challenge on %s — sleeping %.1fs then one reload", url, backoff)
            time.sleep(backoff)
            try:
                page.reload(wait_until="domcontentloaded", timeout=120_000)
                page.wait_for_selector("nav[aria-label=breadcrumb], :text(\"BARKOD\")", timeout=90_000)
            except Exception as exc:
                logging.warning("Post-CF reload wait: %s — %s", url, exc)
            html = _safe_content(page)
            body_text = page.inner_text("body")

        if _is_cloudflare_challenge(body_text, html):
            cf_streak += 1
            logging.error(
                "Still blocked (Cloudflare) on %s [streak=%s/%s] — pass CF in browser, then re-run.",
                url, cf_streak, cf_abort_threshold,
            )
            if cf_streak >= cf_abort_threshold:
                logging.error(
                    "Aborting: %s consecutive CF blocks. Slug list + completed CSV preserved; "
                    "re-run after CF cooldown to resume.", cf_streak,
                )
                return written
            continue
        cf_streak = 0

        pause = _detail_sleep_seconds(
            detail_random=detail_random,
            detail_delay=detail_delay,
            detail_min=detail_min,
            detail_max=detail_max,
        )
        time.sleep(pause)
        _open_detail_tabs(page)
        html = _safe_content(page)
        body_text = page.inner_text("body")
        row = extract_detail(html, url, extra_text=body_text, scrape_dt=scrape_dt)
        if not row_looks_like_drug_detail(row):
            logging.warning("Skip non-product / empty shell (ad or wrong page): %s", url)
            continue
        if incremental and csv_path is not None:
            append_detail_row_csv(csv_path, row, fieldnames)
        elif rows_buffer is not None:
            rows_buffer.append(row)
        written += 1
        if incremental and csv_path is not None:
            logging.info("Saved row %s → %s", written, csv_path)
    return written


def write_csv(rows: list[dict], path: Path) -> None:
    if not rows:
        logging.warning("No rows to write")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(DETAIL_OUTPUT_COLUMNS)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    logging.info("Wrote %s rows → %s", len(rows), path)


def _read_slugs_file(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    seen: set[str] = set()
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        slug = s.split("/")[-1].lower().strip()
        if slug and slug not in seen:
            seen.add(slug)
            out.append(slug)
    return out


def main() -> int:
    setup_logging()
    ap = argparse.ArgumentParser(description="ilacfiyati.com TR drug listing + detail scraper")
    ap.add_argument("--max-pages", type=int, default=None, help="Cap listing pages (default: until empty)")
    ap.add_argument("--max-details", type=int, default=None, help="Cap detail pages for dry run")
    ap.add_argument("--list-delay", type=float, default=DEFAULT_LIST_DELAY)
    ap.add_argument(
        "--list-delay-random",
        action="store_true",
        help="Random sleep between listing pages (see --list-delay-min / --list-delay-max)",
    )
    ap.add_argument("--list-delay-min", type=float, default=DEFAULT_LIST_DELAY_MIN)
    ap.add_argument("--list-delay-max", type=float, default=DEFAULT_LIST_DELAY_MAX)
    ap.add_argument(
        "--cf-abort-threshold",
        type=int,
        default=5,
        help="Abort detail phase after this many CONSECUTIVE Cloudflare blocks (preserves data; resume later).",
    )
    ap.add_argument("--detail-delay", type=float, default=DEFAULT_DETAIL_DELAY)
    ap.add_argument(
        "--detail-delay-random",
        action="store_true",
        help="Random sleep between detail pages (see --detail-delay-min / --detail-delay-max)",
    )
    ap.add_argument("--detail-delay-min", type=float, default=DEFAULT_DETAIL_DELAY_MIN)
    ap.add_argument("--detail-delay-max", type=float, default=DEFAULT_DETAIL_DELAY_MAX)
    ap.add_argument(
        "--links-out",
        type=str,
        default="",
        help="Only crawl listings; write one slug per line to this file (then run with --links-in for details)",
    )
    ap.add_argument(
        "--links-in",
        type=str,
        default="",
        help="Skip listing; load slugs from this file (one per line, or full /ilaclar/slug URLs)",
    )
    ap.add_argument(
        "--out",
        type=str,
        default="",
        help="Output CSV path (default: data/RAW_DATA/TR/001_TR_ilacfiyati_raw_YYYYMMDD.csv)",
    )
    ap.add_argument(
        "--no-incremental",
        action="store_true",
        help="Buffer rows and write once at end (default: append each row with flush+fsync; resume merges existing CSV)",
    )
    ap.add_argument(
        "--no-resume",
        action="store_true",
        help="Do not skip slugs already present in --out CSV (may duplicate rows if file exists)",
    )
    ap.add_argument(
        "--fresh",
        action="store_true",
        help="Delete existing --out CSV before crawl so resume state starts empty",
    )
    args = ap.parse_args()

    headless = os.environ.get("HEADLESS", "1").lower() not in ("0", "false", "no")
    out_path = (
        Path(args.out).expanduser()
        if args.out
        else OUTPUT_DIR / CSV_FILENAME_TEMPLATE.format(date=datetime.now().strftime("%Y%m%d"))
    )

    try:
        from rebrowser_playwright.sync_api import sync_playwright
        logging.info("Using rebrowser_playwright (anti-detection fork)")
    except ImportError:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            logging.error("Install Playwright: pip install playwright && playwright install chromium")
            return 1

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    links_out = Path(args.links_out).expanduser() if args.links_out else None
    links_in = Path(args.links_in).expanduser() if args.links_in else None
    if links_out and links_in:
        logging.error("Use either --links-out or --links-in, not both.")
        return 1
    if links_in and not links_in.is_file():
        logging.error("Missing --links-in file: %s", links_in)
        return 1

    cdp_endpoint = os.environ.get("PLAYWRIGHT_CDP_ENDPOINT")
    with sync_playwright() as p:
        if cdp_endpoint:
            logging.info("Attaching via CDP: %s", cdp_endpoint)
            browser = p.chromium.connect_over_cdp(cdp_endpoint)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context(
                user_agent=USER_AGENT, locale="tr-TR", viewport={"width": 1400, "height": 900},
            )
            ilacfiyati_pages = [pg for pg in ctx.pages if "ilacfiyati.com" in (pg.url or "")]
            if ilacfiyati_pages:
                logging.info("Reusing existing ilacfiyati tab: %s", ilacfiyati_pages[0].url)
        else:
            browser = p.chromium.launch(
                channel="chrome",
                headless=headless,
                args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
            )
            ctx = browser.new_context(
                user_agent=USER_AGENT,
                locale="tr-TR",
                viewport={"width": 1400, "height": 900},
            )
        ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        if cdp_endpoint:
            page = ilacfiyati_pages[0] if ilacfiyati_pages else ctx.new_page()
        else:
            page = ctx.new_page()
        scrape_dt = datetime.now()
        listing_checkpoint = (
            None if links_in else out_path.parent / (out_path.name + ".slugs.jsonl")
        )
        if listing_checkpoint is not None and args.fresh and listing_checkpoint.is_file():
            listing_checkpoint.unlink()
            logging.info("Removed listing checkpoint (--fresh): %s", listing_checkpoint)
        if links_in:
            slugs = _read_slugs_file(links_in)
            logging.info("Loaded %s slugs from %s", len(slugs), links_in)
        else:
            slugs = iter_listing_slugs(
                page, args.max_pages, args.list_delay,
                checkpoint_path=listing_checkpoint,
                list_random=args.list_delay_random,
                list_min=args.list_delay_min,
                list_max=args.list_delay_max,
            )
            logging.info("Total unique slugs: %s", len(slugs))

        if links_out:
            links_out.parent.mkdir(parents=True, exist_ok=True)
            links_out.write_text("\n".join(slugs) + ("\n" if slugs else ""), encoding="utf-8")
            logging.info("Wrote %s slugs → %s (run again with --links-in for detail crawl)", len(slugs), links_out)
            browser.close()
            return 0

        incremental = not args.no_incremental
        if args.fresh and out_path.is_file():
            out_path.unlink()
            logging.info("Removed existing output (--fresh): %s", out_path)

        completed: set[str] = set()
        if not args.no_resume and out_path.is_file():
            completed = load_completed_slugs_from_csv(out_path)
            if completed:
                logging.info("Resume: skipping %s slugs already in %s", len(completed), out_path)

        pending = [s for s in slugs if s.lower() not in completed]
        if not pending:
            logging.info("Nothing to crawl (all %s slugs already saved).", len(slugs))
            browser.close()
            return 0

        rows_buf: list[dict[str, Any]] | None
        if incremental:
            rows_buf = None
        else:
            rows_buf = []
            if not args.no_resume and out_path.is_file() and not args.fresh:
                existing = load_all_rows_from_csv(out_path)
                rows_buf.extend(existing)
                if existing:
                    logging.info("Loaded %s existing rows from %s (merge before write)", len(existing), out_path)

        n_written = scrape_details(
            page,
            pending,
            max_details=args.max_details,
            detail_delay=args.detail_delay,
            detail_random=args.detail_delay_random,
            detail_min=args.detail_delay_min,
            detail_max=args.detail_delay_max,
            scrape_dt=scrape_dt,
            csv_path=out_path if incremental else None,
            incremental=incremental,
            rows_buffer=rows_buf,
            cf_abort_threshold=args.cf_abort_threshold,
        )
        browser.close()

        if not incremental and rows_buf is not None:
            write_csv(rows_buf, out_path)

    return 0 if n_written > 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
