"""Dim_Drug cleanup rules for non-drug placeholder ATC entries."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

import duckdb
import pandas as pd

MEANINGLESS_GENERIC_NAME_KEYS = frozenset(
    {
        "antiinfectives, combinations",
        "combinations",
        "combinations of corticosteroids",
        "electrolytes in combination with other drugs",
        "ordinary salt combinations",
        "ordinary salt combinations and antiflatulents",
        "various",
        "various combinations",
    }
)


def normalize_generic_name_key(name: Any) -> str:
    if name is None or pd.isna(name):
        return ""
    return re.sub(r"\s+", " ", str(name).strip().lower())


def is_meaningless_generic_name(name: Any) -> bool:
    return normalize_generic_name_key(name) in MEANINGLESS_GENERIC_NAME_KEYS


def filter_meaningless_dim_drugs(df: pd.DataFrame) -> pd.DataFrame:
    """Remove broad placeholder rows while preserving real ingredient combinations."""
    if "generic_name_en" not in df.columns:
        return df.copy()
    mask = df["generic_name_en"].map(is_meaningless_generic_name)
    return df.loc[~mask].copy().reset_index(drop=True)


def _table_exists(con: duckdb.DuckDBPyConnection, table_name: str) -> bool:
    return (
        con.execute(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_schema='main' AND table_name = ?",
            [table_name],
        ).fetchone()[0]
        > 0
    )


def _column_exists(con: duckdb.DuckDBPyConnection, table_name: str, column_name: str) -> bool:
    if not _table_exists(con, table_name):
        return False
    return any(
        row[1] == column_name
        for row in con.execute(f'PRAGMA table_info("{table_name}")').fetchall()
    )


def cleanup_meaningless_dim_drugs(
    con: duckdb.DuckDBPyConnection,
    countries: Iterable[str],
) -> dict[str, Any]:
    """Delete placeholder Dim_Drug rows plus dependent Fact_Pricing/detail rows.

    The target set is deliberately narrow: only broad ATC placeholder labels
    without a concrete ingredient anchor are removed. Ingredient-specific
    combination labels such as ``sodium fluoride, combinations`` stay.
    """
    if not _table_exists(con, "Dim_Drug"):
        return {
            "target_drug_ids": [],
            "dim_drug_rows_deleted": 0,
            "fact_pricing_rows_deleted": 0,
            "detail_rows_deleted_by_table": {},
        }
    if not _column_exists(con, "Dim_Drug", "generic_name_en"):
        return {
            "target_drug_ids": [],
            "dim_drug_rows_deleted": 0,
            "fact_pricing_rows_deleted": 0,
            "detail_rows_deleted_by_table": {},
        }

    con.execute("DROP TABLE IF EXISTS _meaningless_dim_drug_ids")
    con.execute("DROP TABLE IF EXISTS _meaningless_fact_refs")
    placeholders = ",".join(["?"] * len(MEANINGLESS_GENERIC_NAME_KEYS))
    con.execute(
        f"""
        CREATE TEMP TABLE _meaningless_dim_drug_ids AS
        SELECT Drug_ID
        FROM Dim_Drug
        WHERE lower(regexp_replace(trim(generic_name_en), '\\s+', ' ', 'g')) IN ({placeholders})
        """,
        sorted(MEANINGLESS_GENERIC_NAME_KEYS),
    )
    target_drug_ids = [
        row[0]
        for row in con.execute(
            "SELECT Drug_ID FROM _meaningless_dim_drug_ids ORDER BY Drug_ID"
        ).fetchall()
    ]

    if not target_drug_ids:
        con.execute("DROP TABLE IF EXISTS _meaningless_dim_drug_ids")
        return {
            "target_drug_ids": [],
            "dim_drug_rows_deleted": 0,
            "fact_pricing_rows_deleted": 0,
            "detail_rows_deleted_by_table": {},
        }

    has_fact = _table_exists(con, "Fact_Pricing")
    if has_fact:
        con.execute("""
            CREATE TEMP TABLE _meaningless_fact_refs AS
            SELECT Country, detail_id
            FROM Fact_Pricing
            WHERE Drug_ID IN (SELECT Drug_ID FROM _meaningless_dim_drug_ids)
              AND detail_id IS NOT NULL
            """)
        fact_rows_deleted = con.execute(
            "SELECT COUNT(*) FROM Fact_Pricing "
            "WHERE Drug_ID IN (SELECT Drug_ID FROM _meaningless_dim_drug_ids)"
        ).fetchone()[0]
    else:
        con.execute("CREATE TEMP TABLE _meaningless_fact_refs (Country VARCHAR, detail_id INTEGER)")
        fact_rows_deleted = 0

    detail_rows_deleted_by_table = {}
    for country in countries:
        country_code = str(country).upper()
        table_name = f"Detail_{country_code}"
        if not _column_exists(con, table_name, "detail_id"):
            continue
        detail_count = con.execute(
            f"""
            SELECT COUNT(*)
            FROM "{table_name}" d
            WHERE d.detail_id IN (
                SELECT detail_id
                FROM _meaningless_fact_refs
                WHERE Country = ?
            )
            """,
            [country_code],
        ).fetchone()[0]
        con.execute(
            f"""
            DELETE FROM "{table_name}"
            WHERE detail_id IN (
                SELECT detail_id
                FROM _meaningless_fact_refs
                WHERE Country = ?
            )
            """,
            [country_code],
        )
        detail_rows_deleted_by_table[table_name] = int(detail_count)

    if has_fact:
        con.execute(
            "DELETE FROM Fact_Pricing "
            "WHERE Drug_ID IN (SELECT Drug_ID FROM _meaningless_dim_drug_ids)"
        )
    dim_rows_deleted = con.execute(
        "SELECT COUNT(*) FROM Dim_Drug "
        "WHERE Drug_ID IN (SELECT Drug_ID FROM _meaningless_dim_drug_ids)"
    ).fetchone()[0]
    con.execute("""
        DELETE FROM Dim_Drug
        WHERE Drug_ID IN (SELECT Drug_ID FROM _meaningless_dim_drug_ids)
        """)
    con.execute("DROP TABLE IF EXISTS _meaningless_fact_refs")
    con.execute("DROP TABLE IF EXISTS _meaningless_dim_drug_ids")

    return {
        "target_drug_ids": target_drug_ids,
        "dim_drug_rows_deleted": int(dim_rows_deleted),
        "fact_pricing_rows_deleted": int(fact_rows_deleted),
        "detail_rows_deleted_by_table": detail_rows_deleted_by_table,
    }
