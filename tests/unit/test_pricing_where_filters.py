"""Unit tests for the shared SQL WHERE-clause builder in pricing routes."""

from bot003.dashboard.cross_country_export import CrossCountryExportPayload
from bot003.dashboard.routes.pricing import _build_where, _PayloadArgs


def _where_for(payload: CrossCountryExportPayload) -> str:
    args = _PayloadArgs(payload)
    where_sql, _params, *_ = _build_where(args)
    return where_sql


def test_default_filter_excludes_year_null_orphans():
    payload = CrossCountryExportPayload(drugId="Drug_X", fxMode="ppp")
    assert "f.Year IS NOT NULL" in _where_for(payload)


def test_combo_filter_also_excludes_year_null_orphans():
    payload = CrossCountryExportPayload(drugId="Drug_X", fxMode="ppp", analyzeCombo=True)
    assert "f.Year IS NOT NULL" in _where_for(payload)
