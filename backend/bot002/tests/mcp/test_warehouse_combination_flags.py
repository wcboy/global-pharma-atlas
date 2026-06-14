from __future__ import annotations

import duckdb
import pandas as pd

from bot002.mcp.tools.warehouse import _infer_combination_flags


def _create_empty_warehouse(path):
    con = duckdb.connect(str(path))
    con.close()


def _get_factory(df: pd.DataFrame):
    columns_by_lower = {column.lower(): column for column in df.columns}

    def get(name: str) -> pd.Series:
        actual = columns_by_lower.get(name.lower())
        if actual is None:
            return pd.Series([None] * len(df))
        return df[actual]

    return get


def test_conflict_flag_alone_is_not_a_combination_signal(tmp_path):
    target_db = tmp_path / "warehouse.duckdb"
    _create_empty_warehouse(target_db)

    conflict_only = pd.DataFrame(
        {
            "Drug_ID": ["Drug_conflict_only"],
            "Conflict_Flag": ["true"],
        }
    )

    conflict_only_flags = _infer_combination_flags(
        country="DE",
        target_db=target_db,
        priced_df=conflict_only,
        drug_ids=conflict_only["Drug_ID"],
        get=_get_factory(conflict_only),
    )

    assert conflict_only_flags.iloc[0] == 0

    real_combo = pd.DataFrame(
        {
            "Drug_ID": ["Drug_real_combo"],
            "Conflict_Flag": [False],
            "TW_Compound_Type": ["compound"],
            "TW_Ingredient": ["metformin+sitagliptin"],
        }
    )

    real_combo_flags = _infer_combination_flags(
        country="TW",
        target_db=target_db,
        priced_df=real_combo,
        drug_ids=real_combo["Drug_ID"],
        get=_get_factory(real_combo),
    )

    assert real_combo_flags.iloc[0] == 1
