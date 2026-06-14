#!/usr/bin/env python3
"""
Unit tests for etl/incremental.py — incremental ETL support.

Tests cover:
- File hash computation
- State loading and saving
- New file detection
- State updates after ETL
- Full rebuild detection
- Last run time retrieval
- Country state clearing
"""

import pytest
import json
import hashlib
import os
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch

# Import the module under test
from etl import incremental


class TestComputeFileHash:
    """Tests for compute_file_hash function."""

    def test_returns_hex_string(self, tmp_path):
        """Hash should be a hexadecimal string."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("test content")
        result = incremental.compute_file_hash(str(test_file))
        assert isinstance(result, str)
        assert all(c in "0123456789abcdef" for c in result)

    def test_hash_length_is_md5(self, tmp_path):
        """MD5 hash should be 32 characters (128 bits = 16 bytes = 32 hex chars)."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("test content")
        result = incremental.compute_file_hash(str(test_file))
        assert len(result) == 32

    def test_hash_is_consistent(self, tmp_path):
        """Same file should produce same hash."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("test content")
        hash1 = incremental.compute_file_hash(str(test_file))
        hash2 = incremental.compute_file_hash(str(test_file))
        assert hash1 == hash2

    def test_hash_changes_with_content(self, tmp_path):
        """Different content should produce different hash."""
        file1 = tmp_path / "file1.txt"
        file2 = tmp_path / "file2.txt"
        file1.write_text("content 1")
        file2.write_text("content 2")
        hash1 = incremental.compute_file_hash(str(file1))
        hash2 = incremental.compute_file_hash(str(file2))
        assert hash1 != hash2

    def test_hash_matches_expected_md5(self, tmp_path):
        """Hash should match expected MD5 for known content."""
        test_file = tmp_path / "known.txt"
        content = b"hello world"
        test_file.write_bytes(content)
        expected = hashlib.md5(content).hexdigest()
        result = incremental.compute_file_hash(str(test_file))
        assert result == expected

    def test_handles_empty_file(self, tmp_path):
        """Should compute hash for empty file."""
        test_file = tmp_path / "empty.txt"
        test_file.write_text("")
        result = incremental.compute_file_hash(str(test_file))
        # MD5 of empty string is d41d8cd98f00b204e9800998ecf8427e
        assert result == "d41d8cd98f00b204e9800998ecf8427e"

    def test_handles_binary_file(self, tmp_path):
        """Should handle binary files correctly."""
        test_file = tmp_path / "binary.bin"
        test_file.write_bytes(b"\x00\x01\x02\x03\xff\xfe\xfd")
        result = incremental.compute_file_hash(str(test_file))
        assert isinstance(result, str)
        assert len(result) == 32

    def test_handles_large_file(self, tmp_path):
        """Should handle files larger than chunk size (65536 bytes)."""
        test_file = tmp_path / "large.bin"
        # Create file larger than 65536 bytes
        large_content = os.urandom(100000)
        test_file.write_bytes(large_content)
        result = incremental.compute_file_hash(str(test_file))
        expected = hashlib.md5(large_content).hexdigest()
        assert result == expected


class TestLoadSaveState:
    """Tests for load_state and save_state functions."""

    def test_load_state_returns_empty_when_no_file(self, tmp_path, monkeypatch):
        """Should return empty state when state file doesn't exist."""
        state_file = tmp_path / "etl_state.json"
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        result = incremental.load_state()

        assert result == {"files": {}, "last_run": {}}

    def test_load_state_returns_existing_data(self, tmp_path, monkeypatch):
        """Should return data from existing state file."""
        state_file = tmp_path / "etl_state.json"
        expected_state = {
            "files": {"file1.csv": "hash123"},
            "last_run": {"TW": "2024-01-01T00:00:00+00:00"}
        }
        state_file.write_text(json.dumps(expected_state))
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        result = incremental.load_state()

        assert result == expected_state

    def test_load_state_handles_corrupt_json(self, tmp_path, monkeypatch):
        """Should return empty state for corrupt JSON file."""
        state_file = tmp_path / "etl_state.json"
        state_file.write_text("{ invalid json }")
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        result = incremental.load_state()

        assert result == {"files": {}, "last_run": {}}

    def test_load_state_handles_empty_file(self, tmp_path, monkeypatch):
        """Should return empty state for empty file."""
        state_file = tmp_path / "etl_state.json"
        state_file.write_text("")
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        result = incremental.load_state()

        assert result == {"files": {}, "last_run": {}}

    def test_save_state_creates_file(self, tmp_path, monkeypatch):
        """Should create state file if it doesn't exist."""
        state_file = tmp_path / "subdir" / "etl_state.json"
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        state = {"files": {"test.csv": "abc123"}, "last_run": {}}
        incremental.save_state(state)

        assert state_file.exists()
        assert json.loads(state_file.read_text()) == state

    def test_save_state_overwrites_existing(self, tmp_path, monkeypatch):
        """Should overwrite existing state file."""
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({"old": "data"}))
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        new_state = {"files": {"new.csv": "newhash"}, "last_run": {}}
        incremental.save_state(new_state)

        assert json.loads(state_file.read_text()) == new_state

    def test_save_state_preserves_unicode(self, tmp_path, monkeypatch):
        """Should preserve Unicode characters in state."""
        state_file = tmp_path / "etl_state.json"
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        state = {"files": {"中文檔案.csv": "hash"}, "last_run": {}}
        incremental.save_state(state)

        content = state_file.read_text(encoding="utf-8")
        assert "中文檔案" in content

    def test_save_load_roundtrip(self, tmp_path, monkeypatch):
        """Should preserve data through save/load cycle."""
        state_file = tmp_path / "etl_state.json"
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        original = {
            "files": {
                "file1.csv": "hash1",
                "file2.xlsx": "hash2"
            },
            "last_run": {
                "TW": "2024-01-15T10:30:00+00:00",
                "US": "2024-01-16T14:20:00+00:00"
            }
        }

        incremental.save_state(original)
        loaded = incremental.load_state()

        assert loaded == original


class TestDetectNewFiles:
    """Tests for detect_new_files function."""

    def test_returns_empty_when_no_country_dir(self, tmp_path, monkeypatch):
        """Should return empty list if country directory doesn't exist."""
        raw_dir = tmp_path / "RAW_DATA"
        state_file = tmp_path / "etl_state.json"
        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", tmp_path)

        result = incremental.detect_new_files("NONEXISTENT")

        assert result == []

    def test_detects_new_file(self, tmp_path, monkeypatch):
        """Should detect files not in state."""
        raw_dir = tmp_path / "RAW_DATA"
        country_dir = raw_dir / "TW"
        country_dir.mkdir(parents=True)
        test_file = country_dir / "new.csv"
        test_file.write_text("col1,col2\n1,2")
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({"files": {}, "last_run": {}}))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", tmp_path)

        result = incremental.detect_new_files("TW")

        assert len(result) == 1
        assert str(test_file) in result

    def test_detects_modified_file(self, tmp_path, monkeypatch):
        """Should detect files with changed hash."""
        raw_dir = tmp_path / "RAW_DATA"
        country_dir = raw_dir / "TW"
        country_dir.mkdir(parents=True)
        test_file = country_dir / "modified.csv"
        test_file.write_text("new content")
        state_file = tmp_path / "etl_state.json"
        old_hash = "old_hash_value_not_matching"
        state_file.write_text(json.dumps({
            "files": {"data/RAW_DATA/TW/modified.csv": old_hash},
            "last_run": {}
        }))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", tmp_path)

        result = incremental.detect_new_files("TW")

        assert len(result) == 1

    def test_skips_unchanged_file(self, tmp_path, monkeypatch):
        """Should not include files with matching hash."""
        # Set up proper path structure: BOT_DIR/data/RAW_DATA/country
        bot_dir = tmp_path / "BOT001"
        raw_dir = bot_dir / "data" / "RAW_DATA"
        country_dir = raw_dir / "TW"
        country_dir.mkdir(parents=True)
        test_file = country_dir / "unchanged.csv"
        test_file.write_text("same content")

        # Compute actual hash from the file
        correct_hash = incremental.compute_file_hash(str(test_file))

        # Key is relative to BOT_DIR
        file_key = "data/RAW_DATA/TW/unchanged.csv"

        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({
            "files": {file_key: correct_hash},
            "last_run": {}
        }))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", bot_dir)

        result = incremental.detect_new_files("TW")

        assert len(result) == 0

    def test_handles_multiple_patterns(self, tmp_path, monkeypatch):
        """Should detect all supported file types."""
        raw_dir = tmp_path / "RAW_DATA"
        country_dir = raw_dir / "US"
        country_dir.mkdir(parents=True)

        csv_file = country_dir / "data.csv"
        xlsx_file = country_dir / "data.xlsx"
        xls_file = country_dir / "data.xls"
        xml_file = country_dir / "data.xml"
        zip_file = country_dir / "data.zip"
        txt_file = country_dir / "readme.txt"  # Not in patterns

        csv_file.write_text("csv")
        xlsx_file.write_text("xlsx")
        xls_file.write_text("xls")
        xml_file.write_text("<xml/>")
        zip_file.write_bytes(b"PK")  # Minimal zip signature
        txt_file.write_text("txt")

        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({"files": {}, "last_run": {}}))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", tmp_path)

        result = incremental.detect_new_files("US")

        # Should find csv, xlsx, xls, xml, zip but not txt
        result_names = [Path(f).name for f in result]
        assert "data.csv" in result_names
        assert "data.xlsx" in result_names
        assert "data.xls" in result_names
        assert "data.xml" in result_names
        assert "data.zip" in result_names
        assert "readme.txt" not in result_names

    def test_handles_nested_directories(self, tmp_path, monkeypatch):
        """Should find files in subdirectories."""
        raw_dir = tmp_path / "RAW_DATA"
        country_dir = raw_dir / "TW"
        nested_dir = country_dir / "subdir" / "deep"
        nested_dir.mkdir(parents=True)
        nested_file = nested_dir / "nested.csv"
        nested_file.write_text("nested content")

        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({"files": {}, "last_run": {}}))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", tmp_path)

        result = incremental.detect_new_files("TW")

        assert len(result) == 1
        assert str(nested_file) in result

    def test_skips_directories(self, tmp_path, monkeypatch):
        """Should not include directories in results."""
        raw_dir = tmp_path / "RAW_DATA"
        country_dir = raw_dir / "TW"
        country_dir.mkdir(parents=True)
        subfolder = country_dir / "subfolder"
        subfolder.mkdir()

        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({"files": {}, "last_run": {}}))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", tmp_path)

        result = incremental.detect_new_files("TW")

        assert result == []


class TestUpdateStateAfterEtl:
    """Tests for update_state_after_etl function."""

    def test_updates_file_hashes(self, tmp_path, monkeypatch):
        """Should add/update file hashes in state."""
        # Set up proper path structure: BOT_DIR/data/RAW_DATA
        bot_dir = tmp_path / "BOT001"
        raw_dir = bot_dir / "data" / "RAW_DATA"
        raw_dir.mkdir(parents=True)
        test_file = raw_dir / "test.csv"
        test_file.write_text("content")
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({"files": {}, "last_run": {}}))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", bot_dir)

        incremental.update_state_after_etl("TW", [str(test_file)])

        state = json.loads(state_file.read_text())
        expected_key = "data/RAW_DATA/test.csv"
        assert expected_key in state["files"]

    def test_updates_last_run_time(self, tmp_path, monkeypatch):
        """Should update last_run time for country."""
        raw_dir = tmp_path / "RAW_DATA"
        raw_dir.mkdir(parents=True)
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({"files": {}, "last_run": {}}))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", tmp_path)

        before = datetime.now(timezone.utc)
        incremental.update_state_after_etl("JP", [])
        after = datetime.now(timezone.utc)

        state = json.loads(state_file.read_text())
        last_run_str = state["last_run"]["JP"]
        last_run = datetime.fromisoformat(last_run_str)

        assert before <= last_run <= after

    def test_preserves_existing_state(self, tmp_path, monkeypatch):
        """Should not remove existing entries."""
        raw_dir = tmp_path / "RAW_DATA"
        raw_dir.mkdir(parents=True)
        test_file = raw_dir / "new.csv"
        test_file.write_text("new")

        state_file = tmp_path / "etl_state.json"
        initial_state = {
            "files": {"existing.csv": "existing_hash"},
            "last_run": {"US": "2024-01-01T00:00:00+00:00"}
        }
        state_file.write_text(json.dumps(initial_state))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", tmp_path)

        incremental.update_state_after_etl("TW", [str(test_file)])

        state = json.loads(state_file.read_text())
        assert "existing.csv" in state["files"]
        assert state["last_run"]["US"] == "2024-01-01T00:00:00+00:00"
        assert "TW" in state["last_run"]

    def test_handles_multiple_files(self, tmp_path, monkeypatch):
        """Should process multiple files in one call."""
        raw_dir = tmp_path / "RAW_DATA"
        raw_dir.mkdir(parents=True)
        file1 = raw_dir / "file1.csv"
        file2 = raw_dir / "file2.csv"
        file1.write_text("content1")
        file2.write_text("content2")
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({"files": {}, "last_run": {}}))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", tmp_path)

        incremental.update_state_after_etl("TW", [str(file1), str(file2)])

        state = json.loads(state_file.read_text())
        assert len(state["files"]) == 2

    def test_handles_empty_file_list(self, tmp_path, monkeypatch):
        """Should update last_run even with no files."""
        raw_dir = tmp_path / "RAW_DATA"
        raw_dir.mkdir(parents=True)
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({"files": {}, "last_run": {}}))

        monkeypatch.setattr(incremental, "RAW_DIR", raw_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)
        monkeypatch.setattr(incremental, "BOT_DIR", tmp_path)

        incremental.update_state_after_etl("KR", [])

        state = json.loads(state_file.read_text())
        assert "KR" in state["last_run"]
        assert state["files"] == {}


class TestShouldRunFull:
    """Tests for should_run_full function."""

    def test_returns_true_when_no_output_file(self, tmp_path, monkeypatch):
        """Should return True if output file doesn't exist."""
        washed_dir = tmp_path / "WASHED_DATA"
        state_file = tmp_path / "etl_state.json"

        monkeypatch.setattr(incremental, "WASHED_DIR", washed_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        result = incremental.should_run_full("TW")

        assert result is True

    def test_returns_false_when_output_exists(self, tmp_path, monkeypatch):
        """Should return False if output file exists."""
        washed_dir = tmp_path / "WASHED_DATA"
        washed_dir.mkdir(parents=True)
        output_file = washed_dir / "002_TW.csv"
        output_file.write_text("col1,col2\n1,2")
        state_file = tmp_path / "etl_state.json"

        monkeypatch.setattr(incremental, "WASHED_DIR", washed_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        result = incremental.should_run_full("TW")

        assert result is False

    def test_ignores_state_file_presence(self, tmp_path, monkeypatch):
        """Should only check output file, not state file."""
        washed_dir = tmp_path / "WASHED_DATA"
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({"files": {"test.csv": "hash"}, "last_run": {}}))

        monkeypatch.setattr(incremental, "WASHED_DIR", washed_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        result = incremental.should_run_full("US")

        assert result is True  # No output file, so full rebuild

    def test_different_countries_independent(self, tmp_path, monkeypatch):
        """Each country should have independent output check."""
        washed_dir = tmp_path / "WASHED_DATA"
        washed_dir.mkdir(parents=True)
        (washed_dir / "002_TW.csv").write_text("data")
        state_file = tmp_path / "etl_state.json"

        monkeypatch.setattr(incremental, "WASHED_DIR", washed_dir)
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        assert incremental.should_run_full("TW") is False
        assert incremental.should_run_full("US") is True


class TestGetLastRunTime:
    """Tests for get_last_run_time function."""

    def test_returns_none_when_no_state(self, tmp_path, monkeypatch):
        """Should return None if state file doesn't exist."""
        state_file = tmp_path / "etl_state.json"
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        result = incremental.get_last_run_time("TW")

        assert result is None

    def test_returns_none_when_country_not_in_state(self, tmp_path, monkeypatch):
        """Should return None if country has no last_run entry."""
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({
            "files": {},
            "last_run": {"US": "2024-01-01T00:00:00+00:00"}
        }))
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        result = incremental.get_last_run_time("TW")

        assert result is None

    def test_returns_timestamp_when_exists(self, tmp_path, monkeypatch):
        """Should return timestamp string if country has last_run."""
        expected_time = "2024-01-15T10:30:00+00:00"
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({
            "files": {},
            "last_run": {"TW": expected_time}
        }))
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        result = incremental.get_last_run_time("TW")

        assert result == expected_time

    def test_handles_multiple_countries(self, tmp_path, monkeypatch):
        """Should return correct time for each country."""
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({
            "files": {},
            "last_run": {
                "TW": "2024-01-01T00:00:00+00:00",
                "US": "2024-01-02T00:00:00+00:00",
                "JP": "2024-01-03T00:00:00+00:00"
            }
        }))
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        assert incremental.get_last_run_time("TW") == "2024-01-01T00:00:00+00:00"
        assert incremental.get_last_run_time("US") == "2024-01-02T00:00:00+00:00"
        assert incremental.get_last_run_time("JP") == "2024-01-03T00:00:00+00:00"
        assert incremental.get_last_run_time("KR") is None


class TestClearCountryState:
    """Tests for clear_country_state function."""

    def test_removes_country_file_entries(self, tmp_path, monkeypatch):
        """Should remove all file entries for the country."""
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({
            "files": {
                "data/RAW_DATA/TW/file1.csv": "hash1",
                "data/RAW_DATA/TW/file2.csv": "hash2",
                "data/RAW_DATA/US/file3.csv": "hash3"
            },
            "last_run": {}
        }))
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        incremental.clear_country_state("TW")

        state = json.loads(state_file.read_text())
        assert "data/RAW_DATA/TW/file1.csv" not in state["files"]
        assert "data/RAW_DATA/TW/file2.csv" not in state["files"]
        assert "data/RAW_DATA/US/file3.csv" in state["files"]

    def test_removes_country_last_run(self, tmp_path, monkeypatch):
        """Should remove last_run entry for the country."""
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({
            "files": {},
            "last_run": {
                "TW": "2024-01-01T00:00:00+00:00",
                "US": "2024-01-02T00:00:00+00:00"
            }
        }))
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        incremental.clear_country_state("TW")

        state = json.loads(state_file.read_text())
        assert "TW" not in state["last_run"]
        assert "US" in state["last_run"]

    def test_preserves_other_countries(self, tmp_path, monkeypatch):
        """Should not affect other countries' data."""
        state_file = tmp_path / "etl_state.json"
        initial_state = {
            "files": {
                "data/RAW_DATA/US/file1.csv": "us_hash",
                "data/RAW_DATA/JP/file2.csv": "jp_hash"
            },
            "last_run": {
                "US": "2024-01-01T00:00:00+00:00",
                "JP": "2024-01-02T00:00:00+00:00"
            }
        }
        state_file.write_text(json.dumps(initial_state))
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        incremental.clear_country_state("TW")

        state = json.loads(state_file.read_text())
        assert state["files"] == initial_state["files"]
        assert state["last_run"] == initial_state["last_run"]

    def test_handles_nonexistent_country(self, tmp_path, monkeypatch):
        """Should not error if country not in state."""
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({
            "files": {"data/RAW_DATA/US/file.csv": "hash"},
            "last_run": {"US": "2024-01-01T00:00:00+00:00"}
        }))
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        # Should not raise
        incremental.clear_country_state("NONEXISTENT")

        state = json.loads(state_file.read_text())
        assert "US" in state["last_run"]

    def test_handles_nested_country_paths(self, tmp_path, monkeypatch):
        """Should correctly identify files by country prefix."""
        state_file = tmp_path / "etl_state.json"
        state_file.write_text(json.dumps({
            "files": {
                "data/RAW_DATA/TW/subdir/file1.csv": "hash1",
                "data/RAW_DATA/TW/deep/nested/file2.csv": "hash2",
                "data/RAW_DATA/TW2/file3.csv": "hash3"  # Different country!
            },
            "last_run": {}
        }))
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        incremental.clear_country_state("TW")

        state = json.loads(state_file.read_text())
        # TW files should be removed
        assert "data/RAW_DATA/TW/subdir/file1.csv" not in state["files"]
        assert "data/RAW_DATA/TW/deep/nested/file2.csv" not in state["files"]
        # TW2 should remain (different country)
        assert "data/RAW_DATA/TW2/file3.csv" in state["files"]

    def test_creates_state_file_if_missing(self, tmp_path, monkeypatch):
        """Should create state file if it doesn't exist."""
        state_file = tmp_path / "etl_state.json"
        monkeypatch.setattr(incremental, "STATE_FILE", state_file)

        incremental.clear_country_state("TW")

        assert state_file.exists()
        state = json.loads(state_file.read_text())
        assert state == {"files": {}, "last_run": {}}
