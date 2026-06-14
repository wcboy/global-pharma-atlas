"""Warehouse builder — bootstrap full warehouse + transactional merge_country.

Two code paths:
    - bootstrap(source=None)        : copy baseline warehouse → PRIMARY_DB,
                                      archiving any existing file first.
    - merge_country(country, fact_df, detail_df, source_file=None)
                                    : transactional per-country replace.
                                      DELETE Detail_<C> + DELETE Fact_Pricing
                                      WHERE Country=<C>, then INSERT new data,
                                      plus an Audit_Log row. Rolls back on error.

The 14-table star schema (Dim_Drug, Dim_ATC, Fact_Pricing, Detail_AU..US,
Audit_Log) plus the 12 auto-id sequences live in the baseline file captured
at T3; bootstrap() simply clones that file so schema + sequences arrive
intact. Rebuilding from raw pricing parquet is deferred — the MCP workflow
only needs merge_country after the initial bootstrap.
"""

from __future__ import annotations

import logging
import shutil
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pandas as pd

from bot002.config import BOT002_DATA_ROOT
from bot002.etl.dim_drug_cleaning import cleanup_meaningless_dim_drugs

logger = logging.getLogger(__name__)

COUNTRIES = ("AU", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US", "US_NADAC")

WAREHOUSE_DIR = BOT002_DATA_ROOT / "04_warehouse"
ARCHIVE_DIR = WAREHOUSE_DIR / "archive"
PRIMARY_DB = WAREHOUSE_DIR / "master_database_v3.duckdb"
BASELINE_DB = WAREHOUSE_DIR / "master_database_v3_baseline.duckdb"
STAGING_DIR = BOT002_DATA_ROOT / "03_staging"


def _archive_existing(db: Path) -> Path | None:
    if not db.exists():
        return None
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    dest = ARCHIVE_DIR / f"master_database_v3_{ts}.duckdb"
    shutil.copy2(db, dest)
    logger.info("Archived existing warehouse → %s", dest)
    return dest


def _table_stats(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in ("Dim_Drug", "Dim_ATC", "Fact_Pricing", "Audit_Log") + tuple(
        f"Detail_{c}" for c in COUNTRIES
    ):
        try:
            out[t] = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        except duckdb.CatalogException:
            out[t] = -1
    return out


_DETAIL_US_NADAC_DDL = """
CREATE TABLE IF NOT EXISTS "Detail_US_NADAC" (
    detail_id INTEGER,
    original_drug_name VARCHAR,
    generic_name_us VARCHAR,
    US_strength VARCHAR,
    US_ndc VARCHAR,
    US_nadac_per_unit VARCHAR,
    US_pricing_unit VARCHAR,
    US_effective_date VARCHAR,
    US_as_of_date VARCHAR,
    US_pharmacy_type VARCHAR,
    US_otc VARCHAR,
    US_explanation_code VARCHAR,
    US_rate_classification VARCHAR,
    US_is_generic VARCHAR,
    US_generic_nadac_per_unit VARCHAR,
    US_generic_effective_date VARCHAR,
    US_source_file VARCHAR,
    "Currency.1" VARCHAR
)
"""

_DETAIL_AU_SPEC_COLUMNS = (
    ("AU_Presentation_Name", "VARCHAR"),
    ("AU_Presentation_Strength_Value", "VARCHAR"),
    ("AU_Presentation_Strength_Unit", "VARCHAR"),
    ("AU_Presentation_Pack_Size", "VARCHAR"),
    ("AU_Presentation_Source", "VARCHAR"),
    ("AU_Pricing_Content_Value", "VARCHAR"),
    ("AU_Pricing_Content_Unit", "VARCHAR"),
)

_FACT_PRICING_BASIS_COLUMNS = (
    ("Quote_Unit", "VARCHAR"),
    ("Normalization_Strategy", "VARCHAR"),
    ("Quote_Category", "VARCHAR"),
    ("Comparable_Unit", "VARCHAR"),
    ("Comparable_Scope", "VARCHAR"),
    ("Country_Pipeline", "VARCHAR"),
    ("Pricing_Evidence", "VARCHAR"),
    ("Resolver_Evidence", "VARCHAR"),
    ("Resolver_Block_Reason", "VARCHAR"),
)


def _ensure_post_baseline_schema(db_path: Path) -> None:
    """Apply additive DDL that was introduced after the baseline was captured.

    Detail_US_NADAC was added in 2026-05-02 to host Medicaid NADAC pricing
    alongside the existing Medicare ASP `Detail_US`. The baseline file ships
    without it, so bootstrap re-applies the DDL to keep the live DB and
    baseline-derived clones structurally identical.
    """
    con = duckdb.connect(str(db_path))
    try:
        tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
        con.execute(_DETAIL_US_NADAC_DDL)
        if "Fact_Pricing" in tables:
            for col, dtype in _FACT_PRICING_BASIS_COLUMNS:
                con.execute(f'ALTER TABLE "Fact_Pricing" ADD COLUMN IF NOT EXISTS "{col}" {dtype}')
        if "Detail_AU" in tables:
            for col, dtype in _DETAIL_AU_SPEC_COLUMNS:
                con.execute(f'ALTER TABLE "Detail_AU" ADD COLUMN IF NOT EXISTS "{col}" {dtype}')
        cleanup_meaningless_dim_drugs(con, COUNTRIES)
    finally:
        con.close()


def bootstrap(source: Path | None = None) -> dict:
    """Install PRIMARY_DB by cloning the baseline warehouse.

    Destructive: archives and removes any existing PRIMARY_DB first. Returns
    metadata including archive path (if any) and table row counts.
    """
    src = Path(source) if source else BASELINE_DB
    if not src.exists():
        raise FileNotFoundError(f"Baseline warehouse not found: {src}")
    WAREHOUSE_DIR.mkdir(parents=True, exist_ok=True)

    archived_to = _archive_existing(PRIMARY_DB)
    PRIMARY_DB.unlink(missing_ok=True)
    shutil.copy2(src, PRIMARY_DB)
    _ensure_post_baseline_schema(PRIMARY_DB)
    logger.info("Bootstrapped warehouse from %s → %s", src, PRIMARY_DB)

    con = duckdb.connect(str(PRIMARY_DB), read_only=True)
    try:
        stats = _table_stats(con)
    finally:
        con.close()

    return {
        "warehouse_path": str(PRIMARY_DB),
        "source": str(src),
        "archived_to": str(archived_to) if archived_to else None,
        "table_stats": stats,
    }


def merge_country(
    country: str,
    fact_df: pd.DataFrame,
    detail_df: pd.DataFrame,
    source_file: str | None = None,
    db_path: Path | None = None,
) -> dict:
    """Replace a single country's Detail + Fact rows transactionally.

    Operates on PRIMARY_DB by default. Does BEGIN / DELETE / INSERT / COMMIT
    so either everything lands or nothing does. Writes one Audit_Log row
    using the baseline `seq_audit_log` sequence.
    """
    country = country.upper()
    if country not in COUNTRIES:
        raise ValueError(f"Unknown country: {country}")

    target = Path(db_path) if db_path else PRIMARY_DB
    if not target.exists():
        raise FileNotFoundError(f"Warehouse missing — run bootstrap() first: {target}")

    con = duckdb.connect(str(target))
    try:
        con.execute("BEGIN TRANSACTION")
        con.execute(f'DELETE FROM "Detail_{country}"')
        con.execute("DELETE FROM Fact_Pricing WHERE Country = ?", [country])

        con.register("_new_detail", detail_df)
        con.register("_new_fact", fact_df)
        con.execute(f'INSERT INTO "Detail_{country}" SELECT * FROM _new_detail')
        con.execute("INSERT INTO Fact_Pricing SELECT * FROM _new_fact")

        # seq_audit_log can lag MAX(log_id) in the baseline snapshot;
        # derive the next id inline so merge works against any seeded DB.
        next_log_id = con.execute("SELECT COALESCE(MAX(log_id), 0) + 1 FROM Audit_Log").fetchone()[
            0
        ]
        con.execute(
            """
            INSERT INTO Audit_Log
                (log_id, timestamp, action, country, affected_rows,
                 description, source_file, checksum)
            VALUES
                (?, CURRENT_TIMESTAMP, ?, ?, ?, ?, ?, NULL)
            """,
            [
                next_log_id,
                "MERGE_COUNTRY",
                country,
                len(fact_df),
                f"merge_country: Fact_Pricing+Detail_{country} replaced",
                source_file,
            ],
        )
        audit_id = next_log_id
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.unregister("_new_detail")
        con.unregister("_new_fact")
        con.close()

    return {
        "country": country,
        "fact_rows_replaced": int(len(fact_df)),
        "detail_rows_replaced": int(len(detail_df)),
        "audit_log_id": int(audit_id),
        "warehouse_path": str(target),
    }
