#!/usr/bin/env python3
"""
Unit tests for etl/common.py shared utilities.
"""

import pytest
import pandas as pd
import logging
import os
from pathlib import Path
from io import StringIO

# Import the module under test
from etl import common


class TestSetupLogger:
    """Tests for setup_logger function."""

    def test_creates_logger_with_country_name(self):
        """Logger should be created with correct name."""
        logger = common.setup_logger("TEST")
        assert logger.name == "ETL.TEST"

    def test_logger_has_info_level(self):
        """Logger should have INFO level."""
        logger = common.setup_logger("TEST")
        assert logger.level == logging.INFO

    def test_logger_has_handler(self):
        """Logger should have at least one handler."""
        logger = common.setup_logger("TEST2")
        assert len(logger.handlers) > 0

    def test_logger_handler_has_correct_format(self):
        """Logger handler should have correct format."""
        logger = common.setup_logger("TEST3")
        handler = logger.handlers[0]
        assert isinstance(handler, logging.StreamHandler)
        # Check formatter contains country code
        fmt = handler.formatter._fmt
        assert "TEST3" in fmt
        assert "%(levelname)s" in fmt
        assert "%(message)s" in fmt

    def test_logger_reuses_existing_handler(self):
        """Calling setup_logger twice should reuse the same handler."""
        logger1 = common.setup_logger("REUSE")
        handler_count = len(logger1.handlers)
        logger2 = common.setup_logger("REUSE")
        assert len(logger2.handlers) == handler_count


class TestReadCsvWithEncoding:
    """Tests for read_csv_with_encoding function."""

    def test_reads_utf8_file(self, sample_csv_utf8):
        """Should successfully read UTF-8 encoded file."""
        df = common.read_csv_with_encoding(sample_csv_utf8)
        assert len(df) == 2
        assert list(df.columns) == ["col1", "col2", "col3"]

    def test_reads_big5_file(self, sample_csv_big5):
        """Should successfully read Big5 encoded file."""
        df = common.read_csv_with_encoding(sample_csv_big5)
        assert len(df) == 1
        assert list(df.columns) == ["col1", "col2"]

    def test_custom_encoding_list(self, sample_csv_utf8):
        """Should use provided encoding list."""
        df = common.read_csv_with_encoding(
            sample_csv_utf8,
            encodings=["utf-8"]
        )
        assert len(df) == 2

    def test_raises_on_invalid_file(self, tmp_path):
        """Should raise ValueError if no encoding works."""
        # Create a file with invalid content (binary garbage)
        bad_file = tmp_path / "bad.csv"
        bad_file.write_bytes(b"\xff\xfe\x00\x00\xff\xff")
        # Use restricted encoding list (latin-1 can decode anything, so exclude it)
        with pytest.raises(ValueError, match="Cannot read file"):
            common.read_csv_with_encoding(
                str(bad_file),
                encodings=["utf-8", "utf-8-sig", "cp950", "big5"]
            )

    def test_logs_successful_read(self, sample_csv_utf8, caplog):
        """Should log info message on successful read."""
        logger = common.setup_logger("TESTLOG")
        with caplog.at_level(logging.INFO):
            df = common.read_csv_with_encoding(sample_csv_utf8, logger=logger)
        assert any("encoding=" in record.message for record in caplog.records)

    def test_returns_dataframe(self, sample_csv_utf8):
        """Should return a pandas DataFrame."""
        df = common.read_csv_with_encoding(sample_csv_utf8)
        assert isinstance(df, pd.DataFrame)


class TestValidateRequiredColumns:
    """Tests for validate_required_columns function."""

    def test_passes_when_all_columns_present(self):
        """Should not raise when all required columns exist."""
        df = pd.DataFrame({"a": [1], "b": [2], "c": [3]})
        common.validate_required_columns(df, ["a", "b"], "TEST")
        # No exception means pass

    def test_raises_when_column_missing(self):
        """Should raise ValueError when column is missing."""
        df = pd.DataFrame({"a": [1], "b": [2]})
        with pytest.raises(ValueError, match="Missing required columns"):
            common.validate_required_columns(df, ["a", "c"], "TEST")

    def test_error_message_includes_country(self):
        """Error message should include country code."""
        df = pd.DataFrame({"a": [1]})
        with pytest.raises(ValueError, match=r"\[COUNTRY_X\]"):
            common.validate_required_columns(df, ["missing"], "COUNTRY_X")

    def test_error_message_lists_all_missing(self):
        """Error message should list all missing columns."""
        df = pd.DataFrame({"a": [1]})
        with pytest.raises(ValueError) as exc_info:
            common.validate_required_columns(df, ["b", "c", "d"], "TEST")
        assert "b" in str(exc_info.value)
        assert "c" in str(exc_info.value)
        assert "d" in str(exc_info.value)

    def test_empty_required_list_passes(self):
        """Empty required list should always pass."""
        df = pd.DataFrame({"a": [1]})
        common.validate_required_columns(df, [], "TEST")


class TestValidateOutput:
    """Tests for validate_output function."""

    def test_passes_for_valid_dataframe(self):
        """Should not raise for valid DataFrame with rows."""
        df = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
        common.validate_output(df, "TEST")
        # No exception means pass

    def test_raises_for_empty_dataframe(self):
        """Should raise ValueError for empty DataFrame."""
        df = pd.DataFrame()
        with pytest.raises(ValueError, match="Output DataFrame is empty"):
            common.validate_output(df, "TEST")

    def test_raises_for_insufficient_rows(self):
        """Should raise when row count below minimum."""
        df = pd.DataFrame({"a": [1]})
        with pytest.raises(ValueError, match="expected >= 10"):
            common.validate_output(df, "TEST", min_rows=10)

    def test_custom_min_rows(self):
        """Should respect custom min_rows parameter."""
        df = pd.DataFrame({"a": [1, 2, 3]})
        common.validate_output(df, "TEST", min_rows=3)
        with pytest.raises(ValueError):
            common.validate_output(df, "TEST", min_rows=4)

    def test_error_message_includes_country(self):
        """Error message should include country code."""
        df = pd.DataFrame()
        with pytest.raises(ValueError, match=r"\[TEST_COUNTRY\]"):
            common.validate_output(df, "TEST_COUNTRY")


class TestWriteOutput:
    """Tests for write_output function."""

    def test_creates_output_directory(self, tmp_path):
        """Should create output directory if it doesn't exist."""
        output_path = tmp_path / "subdir" / "output.csv"
        df = pd.DataFrame({"a": [1], "b": [2]})
        common.write_output(df, str(output_path), "TEST")
        assert output_path.parent.exists()

    def test_writes_csv_file(self, tmp_path):
        """Should write a valid CSV file."""
        output_path = tmp_path / "output.csv"
        df = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
        common.write_output(df, str(output_path), "TEST")
        assert output_path.exists()

        # Verify content
        df_read = pd.read_csv(output_path)
        assert len(df_read) == 2
        assert list(df_read.columns) == ["a", "b"]

    def test_uses_utf8_sig_encoding(self, tmp_path):
        """Should use utf-8-sig encoding (BOM for Excel compatibility)."""
        output_path = tmp_path / "output.csv"
        df = pd.DataFrame({"col": ["value"]})
        common.write_output(df, str(output_path), "TEST")

        # Read raw bytes to check for BOM
        with open(output_path, "rb") as f:
            first_bytes = f.read(3)
        assert first_bytes == b"\xef\xbb\xbf"  # UTF-8 BOM

    def test_writes_without_index(self, tmp_path):
        """Should not write DataFrame index."""
        output_path = tmp_path / "output.csv"
        df = pd.DataFrame({"a": [1]}, index=[100])
        common.write_output(df, str(output_path), "TEST")

        with open(output_path, "r") as f:
            content = f.read()
        assert "Unnamed: 0" not in content

    def test_logs_output_info(self, tmp_path, caplog):
        """Should log output information."""
        logger = common.setup_logger("TESTWRITE")
        output_path = tmp_path / "output.csv"
        df = pd.DataFrame({"a": [1, 2, 3]})

        with caplog.at_level(logging.INFO):
            common.write_output(df, str(output_path), "TEST", logger=logger)

        assert any("Output:" in record.message for record in caplog.records)
        assert any("3 rows" in record.message for record in caplog.records)


class TestMergeIncremental:
    """Tests for merge_incremental function."""

    def test_merges_dataframes(self):
        """Should concatenate existing and new data."""
        df_existing = pd.DataFrame({"id": [1, 2], "value": ["a", "b"]})
        df_new = pd.DataFrame({"id": [3, 4], "value": ["c", "d"]})

        result = common.merge_incremental(df_existing, df_new, "TEST", ["id"])

        assert len(result) == 4
        assert list(result["id"]) == [1, 2, 3, 4]

    def test_deduplicates_on_keys(self):
        """Should deduplicate on specified keys."""
        df_existing = pd.DataFrame({"id": [1, 2], "value": ["a", "b"]})
        df_new = pd.DataFrame({"id": [2, 3], "value": ["new_b", "c"]})

        result = common.merge_incremental(df_existing, df_new, "TEST", ["id"])

        assert len(result) == 3  # 4 rows - 1 duplicate
        # New data should overwrite (keep="last")
        assert result[result["id"] == 2]["value"].values[0] == "new_b"

    def test_keeps_last_on_duplicate(self):
        """Should keep last occurrence when deduplicating."""
        df_existing = pd.DataFrame({"id": [1], "value": ["old"]})
        df_new = pd.DataFrame({"id": [1], "value": ["new"]})

        result = common.merge_incremental(df_existing, df_new, "TEST", ["id"])

        assert len(result) == 1
        assert result["value"].values[0] == "new"

    def test_multiple_dedup_keys(self):
        """Should deduplicate on multiple key columns."""
        df_existing = pd.DataFrame({
            "country": ["US", "US"],
            "date": ["2024-01-01", "2024-01-02"],
            "value": [100, 200]
        })
        df_new = pd.DataFrame({
            "country": ["US", "US"],
            "date": ["2024-01-02", "2024-01-03"],
            "value": [250, 300]
        })

        result = common.merge_incremental(
            df_existing, df_new, "TEST", ["country", "date"]
        )

        assert len(result) == 3
        # 2024-01-02 should have new value
        jan_02 = result[result["date"] == "2024-01-02"]["value"].values[0]
        assert jan_02 == 250

    def test_empty_existing(self):
        """Should handle empty existing DataFrame."""
        df_existing = pd.DataFrame({"id": [], "value": []})
        df_new = pd.DataFrame({"id": [1, 2], "value": ["a", "b"]})

        result = common.merge_incremental(df_existing, df_new, "TEST", ["id"])

        assert len(result) == 2

    def test_empty_new(self):
        """Should handle empty new DataFrame."""
        df_existing = pd.DataFrame({"id": [1, 2], "value": ["a", "b"]})
        df_new = pd.DataFrame({"id": [], "value": []})

        result = common.merge_incremental(df_existing, df_new, "TEST", ["id"])

        assert len(result) == 2

    def test_prints_merge_info(self, capsys):
        """Should print merge information."""
        df_existing = pd.DataFrame({"id": [1], "v": ["a"]})
        df_new = pd.DataFrame({"id": [2, 3], "v": ["b", "c"]})

        common.merge_incremental(df_existing, df_new, "TEST", ["id"])

        captured = capsys.readouterr()
        assert "Merge:" in captured.out
        assert "TEST" in captured.out


class TestApplyColumnMapping:
    """Tests for apply_column_mapping function."""

    def test_renames_columns(self):
        """Should rename columns according to mapping."""
        df = pd.DataFrame({"old_name": [1], "another": [2]})
        mapping = {"old_name": "new_name", "another": "other"}

        result = common.apply_column_mapping(df, mapping)

        assert "new_name" in result.columns
        assert "other" in result.columns
        assert "old_name" not in result.columns

    def test_ignores_missing_columns(self):
        """Should ignore mapping keys not in DataFrame."""
        df = pd.DataFrame({"a": [1]})
        mapping = {"a": "alpha", "missing": "ignored"}

        result = common.apply_column_mapping(df, mapping)

        assert "alpha" in result.columns
        assert "ignored" not in result.columns

    def test_drops_unnamed_columns_by_default(self):
        """Should drop columns starting with 'Unnamed' by default."""
        df = pd.DataFrame({
            "a": [1],
            "Unnamed: 0": [2],
            "Unnamed: 1": [3]
        })

        result = common.apply_column_mapping(df, {})

        assert "a" in result.columns
        assert "Unnamed: 0" not in result.columns
        assert "Unnamed: 1" not in result.columns

    def test_keeps_unnamed_when_configured(self):
        """Should keep Unnamed columns when drop_unnamed=False."""
        df = pd.DataFrame({"a": [1], "Unnamed: 0": [2]})

        result = common.apply_column_mapping(df, {}, drop_unnamed=False)

        assert "Unnamed: 0" in result.columns

    def test_empty_mapping(self):
        """Should handle empty mapping dict."""
        df = pd.DataFrame({"a": [1], "b": [2]})

        result = common.apply_column_mapping(df, {})

        assert list(result.columns) == ["a", "b"]

    def test_returns_dataframe(self):
        """Should return a DataFrame."""
        df = pd.DataFrame({"a": [1]})
        result = common.apply_column_mapping(df, {"a": "alpha"})
        assert isinstance(result, pd.DataFrame)


class TestInjectBaseColumns:
    """Tests for inject_base_columns function."""

    def test_injects_three_columns_at_front(self):
        """Should inject Country, Currency, Source at the front."""
        df = pd.DataFrame({"price": [100], "name": ["item"]})

        result = common.inject_base_columns(df, "US", "USD", "http://example.com")

        assert list(result.columns)[:3] == ["Country", "Currency", "Source"]
        assert "price" in result.columns
        assert "name" in result.columns

    def test_sets_correct_values(self):
        """Should set correct values for injected columns."""
        df = pd.DataFrame({"price": [100]})

        result = common.inject_base_columns(
            df, "TW", "TWD", "https://data.gov.tw"
        )

        assert result["Country"].values[0] == "TW"
        assert result["Currency"].values[0] == "TWD"
        assert result["Source"].values[0] == "https://data.gov.tw"

    def test_preserves_existing_data(self):
        """Should preserve existing data columns."""
        df = pd.DataFrame({
            "price": [100, 200],
            "name": ["item1", "item2"]
        })

        result = common.inject_base_columns(df, "JP", "JPY", "source")

        assert len(result) == 2
        assert list(result["price"]) == [100, 200]
        assert list(result["name"]) == ["item1", "item2"]

    def test_applies_to_all_rows(self):
        """Base columns should have same value for all rows."""
        df = pd.DataFrame({"price": [100, 200, 300]})

        result = common.inject_base_columns(df, "UK", "GBP", "source")

        assert all(result["Country"] == "UK")
        assert all(result["Currency"] == "GBP")
        assert all(result["Source"] == "source")

    def test_returns_dataframe(self):
        """Should return a DataFrame."""
        df = pd.DataFrame({"a": [1]})
        result = common.inject_base_columns(df, "X", "Y", "Z")
        assert isinstance(result, pd.DataFrame)

    def test_column_order(self):
        """Injected columns should be first, in specific order."""
        df = pd.DataFrame({"z": [1], "a": [2]})

        result = common.inject_base_columns(df, "C", "CU", "S")

        assert result.columns[0] == "Country"
        assert result.columns[1] == "Currency"
        assert result.columns[2] == "Source"


class TestEncodingFallbacks:
    """Tests for ENCODING_FALLBACKS constant."""

    def test_has_utf8(self):
        """Should include utf-8 encoding."""
        assert "utf-8" in common.ENCODING_FALLBACKS

    def test_has_utf8_sig(self):
        """Should include utf-8-sig encoding (BOM handling)."""
        assert "utf-8-sig" in common.ENCODING_FALLBACKS

    def test_has_big5(self):
        """Should include big5 encoding for Traditional Chinese."""
        assert "big5" in common.ENCODING_FALLBACKS

    def test_has_cp950(self):
        """Should include cp950 encoding for Traditional Chinese Windows."""
        assert "cp950" in common.ENCODING_FALLBACKS


class TestIntegration:
    """Integration tests combining multiple functions."""

    def test_full_etl_workflow(self, tmp_path):
        """Test a complete ETL workflow using multiple utilities."""
        # Setup
        input_csv = tmp_path / "input.csv"
        input_csv.write_text("product,price,quantity\napple,100,5\nbanana,50,10\n", encoding="utf-8")

        logger = common.setup_logger("INTEGRATION")

        # Read
        df = common.read_csv_with_encoding(str(input_csv), logger=logger)

        # Validate
        common.validate_required_columns(df, ["product", "price"], "INTEGRATION")

        # Transform
        df = common.apply_column_mapping(df, {
            "product": "ProductName",
            "price": "UnitPrice"
        })
        df = common.inject_base_columns(df, "TEST", "TST", "test://source")

        # Validate output
        common.validate_output(df, "INTEGRATION", min_rows=1)

        # Write
        output_path = tmp_path / "output" / "result.csv"
        common.write_output(df, str(output_path), "INTEGRATION", logger=logger)

        # Verify
        assert output_path.exists()
        result = pd.read_csv(output_path)
        assert len(result) == 2
        assert "Country" in result.columns
        assert "ProductName" in result.columns

    def test_merge_workflow(self, tmp_path):
        """Test incremental merge workflow."""
        # Initial data
        df1 = pd.DataFrame({
            "id": [1, 2],
            "value": ["a", "b"]
        })

        # Save and read back
        output_path = tmp_path / "merged.csv"
        common.write_output(df1, str(output_path), "TEST")
        df_existing = pd.read_csv(output_path)

        # New data with update
        df_new = pd.DataFrame({
            "id": [2, 3],
            "value": ["b_updated", "c"]
        })

        # Merge
        df_merged = common.merge_incremental(df_existing, df_new, "TEST", ["id"])

        # Validate and write
        common.validate_output(df_merged, "TEST", min_rows=2)
        common.write_output(df_merged, str(output_path), "TEST")

        # Verify
        final = pd.read_csv(output_path)
        assert len(final) == 3
        assert final[final["id"] == 2]["value"].values[0] == "b_updated"
