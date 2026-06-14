"""Smoke tests for animated viz functions."""

from __future__ import annotations

import pandas as pd
import pytest


@pytest.fixture
def out_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT003_OUTPUT_DIR", str(tmp_path))
    import importlib

    import bot003.config

    importlib.reload(bot003.config)
    return tmp_path


def test_animated_chart(out_dir, tmp_path):
    from bot003.viz.animated import generate_animated_chart

    csv = tmp_path / "x.csv"
    pd.DataFrame({"t": list(range(10)), "v": list(range(10))}).to_csv(csv, index=False)
    generate_animated_chart(str(csv), "t", "v", output_path=str(out_dir / "a.gif"))
    assert (out_dir / "a.gif").stat().st_size > 1000


def test_bar_race(out_dir, tmp_path):
    from bot003.viz.animated import generate_bar_race

    csv = tmp_path / "x.csv"
    df = pd.DataFrame(
        {
            "t": [1, 1, 1, 2, 2, 2, 3, 3, 3],
            "e": ["A", "B", "C"] * 3,
            "v": [10, 20, 30, 15, 25, 35, 12, 22, 32],
        }
    )
    df.to_csv(csv, index=False)
    generate_bar_race(str(csv), "t", "e", "v", top_n=3, output_path=str(out_dir / "race.gif"))
    assert (out_dir / "race.gif").stat().st_size > 1000
