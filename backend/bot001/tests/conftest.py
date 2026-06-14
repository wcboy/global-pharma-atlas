"""
Shared pytest fixtures for BOT001 tests.
"""

import pytest
import os
import sys
from pathlib import Path

# Add BOT001 to path for imports
BOT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(BOT_DIR))

@pytest.fixture(scope="session")
def bot_dir():
    """Return BOT001 root directory."""
    return BOT_DIR

@pytest.fixture(scope="session")
def raw_data_dir(bot_dir):
    """Return RAW_DATA directory."""
    return bot_dir / "data" / "RAW_DATA"

@pytest.fixture(scope="session")
def washed_data_dir(bot_dir):
    """Return WASHED_DATA directory."""
    return bot_dir / "data" / "WASHED_DATA"

@pytest.fixture
def sample_csv_utf8(tmp_path):
    """Create a sample UTF-8 CSV file."""
    csv_file = tmp_path / "sample_utf8.csv"
    csv_file.write_text("col1,col2,col3\n1,2,3\n4,5,6\n", encoding="utf-8")
    return str(csv_file)

@pytest.fixture
def sample_csv_big5(tmp_path):
    """Create a sample Big5 encoded CSV file."""
    csv_file = tmp_path / "sample_big5.csv"
    csv_file.write_text("col1,col2\n中文,測試\n", encoding="big5")
    return str(csv_file)
