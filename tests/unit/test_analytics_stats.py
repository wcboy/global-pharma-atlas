"""Unit tests for bot003.analytics.stats (analyze_csv / pivot_table / statistical_test)."""

import pandas as pd


def test_analyze_csv(tmp_path):
    from bot003.analytics.stats import analyze_csv

    p = tmp_path / "x.csv"
    pd.DataFrame({"a": [1, 2, 3, None], "b": ["x", "y", "z", "w"]}).to_csv(p, index=False)
    info = analyze_csv(str(p), head_rows=2)
    assert info["shape"] == [4, 2]
    assert "a" in info["dtypes"]
    assert info["missing"]["a"] == 1
    assert len(info["sample"]) == 2


def test_pivot_table(tmp_path):
    from bot003.analytics.stats import pivot_table

    p = tmp_path / "x.csv"
    pd.DataFrame(
        {
            "year": [2020, 2020, 2021, 2021],
            "country": ["US", "CN", "US", "CN"],
            "price": [10, 5, 12, 6],
        }
    ).to_csv(p, index=False)
    out = pivot_table(str(p), index="year", columns="country", values="price")
    assert "path" in out
    assert "preview" in out


def test_statistical_test_ttest(tmp_path):
    from bot003.analytics.stats import statistical_test

    p = tmp_path / "x.csv"
    pd.DataFrame({"a": [1, 2, 3, 4, 5], "b": [10, 11, 12, 13, 14]}).to_csv(p, index=False)
    result = statistical_test(str(p), test_type="t-test", cols=["a", "b"])
    assert "statistic" in result
    assert "pvalue" in result
