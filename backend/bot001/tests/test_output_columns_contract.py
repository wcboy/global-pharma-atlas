"""
Contract: each country's 002_*.csv header equals its module's OUTPUT_COLUMNS.

Rule: OUTPUT_COLUMNS = COMMON block + country-specific block. The CSV header
is the source of truth for downstream consumers, so the module's declaration
must not drift from the file it produces.

CN is the single sanctioned exception: it may have one or more trailing
`CN_transaction_status_YYYYMM` columns that are dynamically appended per
data snapshot. Those extras are allowed but everything before them must
still match OUTPUT_COLUMNS exactly.
"""

import importlib
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

BOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BOT))
sys.path.insert(0, str(BOT / "etl"))

WASHED = BOT / "data" / "WASHED_DATA"

COUNTRY_MODULES = {
    "AU": "price_policy_fact_au",
    "CA_BC": "price_policy_fact_ca_bc",
    "CN": "price_policy_fact_cn",
    "DE": "price_policy_fact_de",
    "FR": "price_policy_fact_fr",
    "IT": "price_policy_fact_it",
    "JP": "price_policy_fact_jp",
    "KR": "price_policy_fact_kr",
    "TW": "price_policy_fact_tw",
    "UK": "price_policy_fact_uk",
    "US": "price_policy_fact_us",
}

CN_DYNAMIC_RE = re.compile(r"^CN_transaction_status_\d{6}$")


@pytest.mark.parametrize("country,modname", list(COUNTRY_MODULES.items()))
def test_csv_header_matches_output_columns(country, modname):
    mod = importlib.import_module(f"etl.{modname}")
    declared = list(mod.OUTPUT_COLUMNS)
    csv_path = WASHED / f"002_{country}.csv"
    if not csv_path.exists():
        pytest.skip(f"{csv_path.name} not present (large washed pipeline output, not shipped)")
    actual = pd.read_csv(csv_path, nrows=0, encoding="utf-8-sig").columns.tolist()

    if country == "CN":
        # Strip trailing CN_transaction_status_YYYYMM columns — sanctioned dynamic extras
        trailing_dynamic = []
        while actual and CN_DYNAMIC_RE.match(actual[-1]):
            trailing_dynamic.insert(0, actual.pop())
        assert trailing_dynamic, (
            "CN CSV is expected to have at least one CN_transaction_status_YYYYMM column"
        )

    assert actual == declared, (
        f"{country}: CSV header drifted from OUTPUT_COLUMNS.\n"
        f"  Declared ({len(declared)}): {declared}\n"
        f"  Actual   ({len(actual)}): {actual}"
    )
