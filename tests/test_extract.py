"""Tests for the extract stage."""

from __future__ import annotations

import pandas as pd
import pytest

from src.extract import REQUIRED_COLUMNS, ExtractError, extract

CSV_HEADER = "transaction_id,date,amount,product_id,store_id\n"


def write_csv(path, body: str) -> str:
    """Write a CSV file with the standard header and return its path.

    Args:
        path: Destination path (typically inside a tmp_path fixture).
        body: Rows to append after the header.

    Returns:
        The path as a string.
    """
    path.write_text(CSV_HEADER + body, encoding="utf-8")
    return str(path)


def test_extract_loads_correct_number_of_rows(tmp_path):
    """A well-formed CSV yields one DataFrame row per data line."""
    source = write_csv(
        tmp_path / "transactions.csv",
        "TXN-001,2024-01-01,10.50,PRD-101,STR-01\n"
        "TXN-002,2024-01-02,20.00,PRD-102,STR-02\n"
        "TXN-003,2024-01-03,30.25,PRD-103,STR-03\n",
    )

    df = extract(source)

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 3


def test_extract_returns_all_required_columns(tmp_path):
    """The extracted frame exposes every required column."""
    source = write_csv(
        tmp_path / "transactions.csv", "TXN-001,2024-01-01,10.50,PRD-101,STR-01\n"
    )

    df = extract(source)

    assert list(df.columns) == REQUIRED_COLUMNS


def test_extract_reads_values_as_strings(tmp_path):
    """Values are read verbatim as strings so transform can validate them."""
    source = write_csv(
        tmp_path / "transactions.csv", "TXN-001,2024-01-01,10.50,PRD-101,STR-01\n"
    )

    df = extract(source)

    assert df.loc[0, "amount"] == "10.50"
    assert not pd.api.types.is_numeric_dtype(df["amount"])


def test_extract_preserves_malformed_values(tmp_path):
    """Bad values survive extraction rather than being coerced or dropped."""
    source = write_csv(
        tmp_path / "transactions.csv",
        "TXN-001,not-a-date,-5.00,PRD-101,\n"
        "TXN-001,2024-01-02,abc,PRD-102,STR-02\n",
    )

    df = extract(source)

    assert len(df) == 2
    assert df.loc[0, "date"] == "not-a-date"
    assert df.loc[1, "amount"] == "abc"


def test_extract_raises_on_missing_file(tmp_path):
    """A nonexistent path raises ExtractError with a clear message."""
    missing = tmp_path / "does_not_exist.csv"

    with pytest.raises(ExtractError, match="not found"):
        extract(missing)


def test_extract_raises_on_directory_path(tmp_path):
    """Pointing at a directory raises ExtractError rather than an OSError."""
    with pytest.raises(ExtractError, match="not a file"):
        extract(tmp_path)


def test_extract_raises_on_empty_file(tmp_path):
    """A zero-byte file raises ExtractError."""
    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")

    with pytest.raises(ExtractError, match="empty"):
        extract(empty)


def test_extract_raises_on_missing_required_column(tmp_path):
    """A CSV lacking a required column raises ExtractError naming the column."""
    source = tmp_path / "partial.csv"
    source.write_text(
        "transaction_id,date,amount,product_id\nTXN-001,2024-01-01,10.50,PRD-101\n",
        encoding="utf-8",
    )

    with pytest.raises(ExtractError, match="store_id"):
        extract(source)


def test_extract_raises_on_malformed_csv(tmp_path):
    """A structurally broken CSV raises ExtractError, not a pandas error."""
    source = tmp_path / "broken.csv"
    # A row with more fields than the header makes the C parser give up.
    source.write_text(
        CSV_HEADER + "TXN-001,2024-01-01,10.50,PRD-101,STR-01,extra,extra,extra\n",
        encoding="utf-8",
    )

    with pytest.raises(ExtractError, match="malformed"):
        extract(source)


def test_extract_reads_the_bundled_sample_data(sample_csv_path):
    """The shipped sample dataset loads and contains 100 rows."""
    df = extract(sample_csv_path)

    assert len(df) == 100
    assert list(df.columns) == REQUIRED_COLUMNS
