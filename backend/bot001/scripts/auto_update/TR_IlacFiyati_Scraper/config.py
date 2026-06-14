"""TR ilacfiyati.com scraper — paths and constants."""

from pathlib import Path

BOT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
OUTPUT_DIR = BOT_ROOT / "data" / "RAW_DATA" / "TR"
LOG_DIR = Path(__file__).resolve().parent / "logs"

LIST_URL_TEMPLATE = "https://ilacfiyati.com/ilaclar?pg={page}"
SITE_ORIGIN = "https://ilacfiyati.com"

# CSV aligned with other auto_update scrapers (e.g. NHS): dated snapshot + source URL
CSV_FILENAME_TEMPLATE = "001_TR_ilacfiyati_raw_{date}.csv"

# Paths that look like /ilaclar/<slug> but are not product detail pages
SLUG_BLOCKLIST = frozenset(
    {
        "ilaclar",
    }
)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Polite delay between detail requests (seconds)
DEFAULT_DETAIL_DELAY = 1.2
DEFAULT_LIST_DELAY = 1.0

# Random detail pacing (recommended for Cloudflare / rate limits)
DEFAULT_DETAIL_DELAY_MIN = 3.0
DEFAULT_DETAIL_DELAY_MAX = 8.0

# Random listing pacing (mirrors detail; CF rate-limits flat 1s/page after ~50 pages)
DEFAULT_LIST_DELAY_MIN = 3.0
DEFAULT_LIST_DELAY_MAX = 8.0
