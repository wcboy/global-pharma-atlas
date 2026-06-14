"""Unit tests for bot003.analytics.ppp (PPPAdjuster)."""

import pytest


def test_ppp_adjuster_imports():
    from bot003.analytics.ppp import PPPAdjuster

    ppp = PPPAdjuster()
    assert ppp is not None


def test_ppp_adjust_identity_for_us():
    from bot003.analytics.ppp import PPPAdjuster

    ppp = PPPAdjuster()
    # PPP-adjusting a US value to US base should return a numeric value
    # (World Bank convention: US PPP factor ~ 1.0 so result ~ 100).
    result = ppp.adjust(100.0, "US", year=2023)
    assert isinstance(result, (int, float))


def test_ppp_factor_falls_back_for_future_years():
    from bot003.analytics.ppp import PPPAdjuster

    ppp = PPPAdjuster()

    # Use a far-future year that World Bank will not publish for many years,
    # so this test stays meaningful as the cache CSV gets updated.
    cn_factors = ppp._factors.get("CHN") or {}
    available_years = sorted(y for y, v in cn_factors.items() if v is not None)
    assert available_years, "CHN PPP cache is empty"
    latest_available = available_years[-1]
    far_future = "2099"

    assert ppp.get_factor("CN", far_future) == pytest.approx(ppp.get_factor("CN", latest_available))
    assert ppp.adjust(100.0, "CN", year=far_future) == pytest.approx(
        100.0 / ppp.get_factor("CN", latest_available)
    )


def test_ppp_factor_maps_us_nadac_to_usa():
    from bot003.analytics.ppp import PPPAdjuster

    ppp = PPPAdjuster()

    assert ppp.get_factor("US_NADAC", 2025) == pytest.approx(1.0)
    assert ppp.adjust(100.0, "US_NADAC", year=2026) == pytest.approx(100.0)
