"""Unit tests for bot003.analytics.fx (FXConverter)."""

import pytest


def test_fx_converter_imports():
    from bot003.analytics.fx import FXConverter

    fx = FXConverter()
    assert fx is not None


def test_fx_convert_known_pair():
    from bot003.analytics.fx import FXConverter

    fx = FXConverter()
    # USD -> USD must be identity
    assert fx.convert(100.0, "USD", "USD") == pytest.approx(100.0)


def test_fx_convert_unknown_pair_returns_none_or_raises():
    from bot003.analytics.fx import FXConverter

    fx = FXConverter()
    # Should not crash on unknown currency; returns None or raises ValueError/KeyError
    try:
        result = fx.convert(100.0, "XXX", "USD")
        assert result is None
    except (ValueError, KeyError):
        pass
