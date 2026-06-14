"""Unit tests for bot003.analytics.its_did (segmented regression / DID)."""

import pandas as pd


def test_its_compute_returns_segments():
    from bot003.analytics.its_did import compute_its

    df = pd.DataFrame(
        {
            "time": list(range(20)),
            "outcome": list(range(20)),
        }
    )
    result = compute_its(df, time_col="time", outcome_col="outcome", intervention_index=10)
    assert "pre_slope" in result
    assert "post_slope" in result
    assert "level_change" in result


def test_did_compute_returns_effect():
    from bot003.analytics.its_did import compute_did

    df = pd.DataFrame(
        {
            "treatment": [0] * 10 + [1] * 10,
            "post": [0] * 5 + [1] * 5 + [0] * 5 + [1] * 5,
            "outcome": [
                10,
                11,
                12,
                13,
                14,
                15,
                16,
                17,
                18,
                19,
                20,
                21,
                22,
                23,
                24,
                30,
                31,
                32,
                33,
                34,
            ],
        }
    )
    result = compute_did(df, treatment_col="treatment", post_col="post", outcome_col="outcome")
    assert "did_effect" in result
    assert isinstance(result["did_effect"], float)
