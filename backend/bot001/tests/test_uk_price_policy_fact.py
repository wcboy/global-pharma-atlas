import sys
from pathlib import Path

import pandas as pd

BOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BOT))
sys.path.insert(0, str(BOT / "etl"))

from etl.price_policy_fact_uk import _transform_data


def test_uk_transform_converts_pence_to_gbp_without_overwrite():
    raw = pd.DataFrame(
        [
            {
                "date": "2026-04-01",
                "vmpp": "Apixaban 5mg tablets 56 tablet",
                "price_pence": 103,
                "pack_size": 56,
                "concession": "",
                "product": "uk-product",
                "tariff_category": "Part VIIIA Category M",
                "vmpp_id": "123",
            }
        ]
    )

    transformed = _transform_data(raw)

    assert transformed.loc[0, "UK_price_gbp"] == 1.03
    assert transformed.loc[0, "UK_pack_size_raw"] == 56
    assert transformed.loc[0, "UK_strength"] == "5mg"
