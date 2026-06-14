"""
common.py — shared re-exports for the pricing subsystem.

Replaces the legacy db_build.pricing_common sys.path shim.
Usage:
    from bot002.pricing.common import parse_spec, SpecResult
"""

from __future__ import annotations

from bot002.pricing.spec_parser import SpecResult
from bot002.pricing.spec_parser import parse_specification as parse_spec

__all__ = ["parse_spec", "SpecResult"]
