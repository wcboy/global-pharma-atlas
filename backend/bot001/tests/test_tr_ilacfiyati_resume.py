"""TR scraper resume / incremental CSV (no network)."""

import sys
from pathlib import Path

SCRAPER_DIR = Path(__file__).resolve().parent.parent / "scripts" / "auto_update" / "TR_IlacFiyati_Scraper"
sys.path.insert(0, str(SCRAPER_DIR))

from parser import DETAIL_OUTPUT_COLUMNS  # noqa: E402
from scraper import (  # noqa: E402
    append_detail_row_csv,
    load_all_rows_from_csv,
    load_completed_slugs_from_csv,
)


def _minimal_row(slug: str) -> dict:
    row = {k: "" for k in DETAIL_OUTPUT_COLUMNS}
    row["slug"] = slug
    row["detail_url"] = f"https://ilacfiyati.com/ilaclar/{slug}"
    row["original_drug_name"] = "X"
    row["barcode"] = "123"
    return row


def test_append_then_resume_skips_slug(tmp_path: Path) -> None:
    p = tmp_path / "raw.csv"
    append_detail_row_csv(p, _minimal_row("alpha"), list(DETAIL_OUTPUT_COLUMNS))
    append_detail_row_csv(p, _minimal_row("beta"), list(DETAIL_OUTPUT_COLUMNS))
    done = load_completed_slugs_from_csv(p)
    assert done == {"alpha", "beta"}
    all_rows = load_all_rows_from_csv(p)
    assert len(all_rows) == 2
    assert {r["slug"] for r in all_rows} == {"alpha", "beta"}
