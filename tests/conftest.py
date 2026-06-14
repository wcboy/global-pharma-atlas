from pathlib import Path

import pytest

FIXTURE_DB = Path(__file__).parent / "fixtures" / "tiny_warehouse.duckdb"


@pytest.fixture(scope="session")
def tiny_db_path() -> str:
    return str(FIXTURE_DB)


@pytest.fixture
def tmp_output_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT003_OUTPUT_DIR", str(tmp_path))
    # Force re-read of Settings
    import importlib

    import bot003.config as cfg

    importlib.reload(cfg)
    return tmp_path
