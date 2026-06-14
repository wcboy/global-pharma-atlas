import json
from pathlib import Path

import pandas as pd

FIXTURE_ROOT = Path(__file__).parent / "fixtures"
COUNTRIES = ["AU", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US"]


def test_all_resolver_fixtures_present():
    missing = [
        c
        for c in COUNTRIES
        if not (FIXTURE_ROOT / "resolver" / f"{c}_resolved_sample.csv").exists()
    ]
    assert not missing, f"Missing resolver fixtures: {missing}"


def test_all_pricing_fixtures_present():
    missing = [
        c for c in COUNTRIES if not (FIXTURE_ROOT / "pricing" / f"{c}_adapted_sample.csv").exists()
    ]
    assert not missing, f"Missing pricing fixtures: {missing}"


def test_pricing_fixture_schema():
    """Every pricing fixture has the 9 adapter_* columns and ~30 rows."""
    required_cols = {
        "adapter_price_raw",
        "adapter_price_source",
        "adapter_spec_value",
        "adapter_spec_unit",
        "adapter_spec_source",
        "adapter_is_liquid",
        "adapter_pack_size",
        "adapter_currency",
        "adapter_warnings",
    }
    for c in COUNTRIES:
        df = pd.read_csv(FIXTURE_ROOT / "pricing" / f"{c}_adapted_sample.csv")
        assert required_cols <= set(df.columns), f"{c} missing: {required_cols - set(df.columns)}"
        assert 20 <= len(df) <= 40, f"{c} has {len(df)} rows, expected ~30"
        # warnings must parse as JSON list
        for w in df["adapter_warnings"].fillna("[]"):
            parsed = json.loads(w)
            assert isinstance(parsed, list)
