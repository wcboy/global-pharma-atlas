"""Shared SQL helpers for Cross-Country native-price adjustments."""

from __future__ import annotations

from typing import Any


def sql_numeric(expr: str) -> str:
    """Parse numeric detail columns stored as text with comma decimals."""
    return f"TRY_CAST(REPLACE(NULLIF(TRIM(CAST({expr} AS VARCHAR)), ''), ',', '.') AS DOUBLE)"


def it_public_fallback_condition(alias: str = "dit") -> str:
    """Rows where BOT002 fell back to IT public price rather than ex-factory."""
    ex_factory = sql_numeric(f"{alias}.IT_Ex_Factory_Price")
    public = sql_numeric(f"{alias}.IT_Public_Price")
    return f"{ex_factory} IS NULL AND {public} IS NOT NULL"


def parse_detail_number(value: Any) -> float | None:
    """Parse detail-table numeric values for export audit flags."""
    if value is None:
        return None
    text = str(value).strip().replace(",", ".")
    if not text or text == "-":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def it_public_fallback_row(row: dict[str, Any]) -> bool:
    return (
        parse_detail_number(row.get("IT_Ex_Factory_Price")) is None
        and parse_detail_number(row.get("IT_Public_Price")) is not None
    )
