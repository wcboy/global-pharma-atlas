"""Geo / China province endpoints.

Only contains province-level breakdowns today; the legacy backend had
/api/country/CN/provinces. More map-specific endpoints (heatmaps, regional
aggregates) may land here later.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request
from pydantic import BaseModel, Field, ValidationError

from bot003.db import get_db

from .._util import (
    internal_error_response,
    sanitize_row,
    validation_error_response,
)

bp = Blueprint("map", __name__)


class ProvincesParams(BaseModel):
    drug_id: str = Field(min_length=1, max_length=80)
    year: int = Field(default=2024, ge=1990, le=2100)


@bp.route("/api/country/CN/provinces", methods=["GET"])
def get_cn_provinces():
    """Province-level pricing breakdown with activity status."""
    try:
        params = ProvincesParams(**request.args.to_dict())
    except ValidationError as e:
        return validation_error_response(e)

    sql = """
    SELECT
        d.CN_province as province,
        COUNT(*) as record_count,
        MEDIAN(f.Unit_Price_Raw) as median_price,
        MIN(f.Unit_Price_Raw) as min_price,
        MAX(f.Unit_Price_Raw) as max_price,
        SUM(CASE WHEN d.CN_transaction_status_202506 LIKE '%活跃区%'
                 AND d.CN_transaction_status_202506 NOT LIKE '%不活跃区%'
                 THEN 1 ELSE 0 END) as active_count
    FROM Fact_Pricing f
    JOIN Detail_CN d ON f.detail_id = d.detail_id
    WHERE f.Drug_ID = ? AND f.Country = 'CN' AND f.Year = ?
      AND d.CN_province IS NOT NULL
      AND d.CN_province != '' AND d.CN_province != '省份'
    GROUP BY d.CN_province
    ORDER BY median_price DESC
    """
    try:
        con = get_db()
        try:
            df = con.execute(sql, [params.drug_id, params.year]).df()
            return jsonify(
                {
                    "drug_id": params.drug_id,
                    "year": params.year,
                    "provinces": [sanitize_row(r) for r in df.to_dict(orient="records")],
                }
            )
        finally:
            con.close()
    except Exception:
        return internal_error_response()
