"""Tests for the transform stage."""

from __future__ import annotations

import pandas as pd
import pytest

from src.transform import OUTPUT_COLUMNS, ValidationSummary, transform


def raw_frame(rows: list[dict]) -> pd.DataFrame:
    """Build a raw-shaped DataFrame (all string values) from row dicts.

    Args:
        rows: Row dictionaries; missing keys default to a valid value.

    Returns:
        A DataFrame with the five raw source columns.
    """
    defaults = {
        "transaction_id": "TXN-001",
        "date": "2024-01-01",
        "amount": "10.00",
        "product_id": "PRD-101",
        "store_id": "STR-01",
    }
    return pd.DataFrame([{**defaults, **row} for row in rows])


def test_transform_keeps_clean_rows_untouched():
    """Rows with no problems all survive."""
    df = raw_frame(
        [
            {"transaction_id": "TXN-001"},
            {"transaction_id": "TXN-002"},
            {"transaction_id": "TXN-003"},
        ]
    )

    cleaned, summary = transform(df)

    assert len(cleaned) == 3
    assert summary.rows_in == 3
    assert summary.rows_out == 3
    assert summary.rows_dropped == 0


def test_transform_returns_expected_columns():
    """The cleaned frame has exactly the documented output columns."""
    cleaned, _ = transform(raw_frame([{}]))

    assert list(cleaned.columns) == OUTPUT_COLUMNS


def test_transform_removes_rows_with_null_critical_values():
    """Rows missing any critical column are dropped and counted."""
    df = raw_frame(
        [
            {"transaction_id": "TXN-001"},
            {"transaction_id": "TXN-002", "amount": None},
            {"transaction_id": "TXN-003", "store_id": None},
            {"transaction_id": None},
            {"transaction_id": "TXN-005", "product_id": None},
        ]
    )

    cleaned, summary = transform(df)

    assert len(cleaned) == 1
    assert summary.dropped_missing_critical == 4
    assert cleaned.loc[0, "transaction_id"] == "TXN-001"


def test_transform_treats_blank_strings_as_missing():
    """Empty and whitespace-only values count as nulls."""
    df = raw_frame(
        [
            {"transaction_id": "TXN-001"},
            {"transaction_id": "TXN-002", "store_id": ""},
            {"transaction_id": "TXN-003", "amount": "   "},
        ]
    )

    cleaned, summary = transform(df)

    assert len(cleaned) == 1
    assert summary.dropped_missing_critical == 2


def test_transform_removes_duplicate_transaction_ids():
    """Only the first row for a repeated transaction_id is kept."""
    df = raw_frame(
        [
            {"transaction_id": "TXN-001", "amount": "10.00"},
            {"transaction_id": "TXN-001", "amount": "99.00"},
            {"transaction_id": "TXN-002"},
            {"transaction_id": "TXN-002"},
            {"transaction_id": "TXN-003"},
        ]
    )

    cleaned, summary = transform(df)

    assert len(cleaned) == 3
    assert cleaned["transaction_id"].is_unique
    assert summary.dropped_duplicate_id == 2
    # "keep first" means the original amount wins.
    assert cleaned.loc[0, "amount"] == 10.0


def test_transform_drops_negative_and_zero_amounts():
    """Amounts must be strictly positive."""
    df = raw_frame(
        [
            {"transaction_id": "TXN-001", "amount": "10.00"},
            {"transaction_id": "TXN-002", "amount": "-45.50"},
            {"transaction_id": "TXN-003", "amount": "0"},
            {"transaction_id": "TXN-004", "amount": "0.01"},
        ]
    )

    cleaned, summary = transform(df)

    assert len(cleaned) == 2
    assert summary.dropped_non_positive_amount == 2
    assert (cleaned["amount"] > 0).all()


def test_transform_drops_non_numeric_amounts():
    """Amounts that cannot be parsed as numbers are dropped and counted."""
    df = raw_frame(
        [
            {"transaction_id": "TXN-001", "amount": "10.00"},
            {"transaction_id": "TXN-002", "amount": "abc"},
        ]
    )

    cleaned, summary = transform(df)

    assert len(cleaned) == 1
    assert summary.dropped_invalid_amount == 1


def test_transform_casts_amount_to_float():
    """The amount column comes back as a float dtype."""
    cleaned, _ = transform(raw_frame([{"amount": "123.45"}]))

    assert cleaned["amount"].dtype == "float64"
    assert cleaned.loc[0, "amount"] == pytest.approx(123.45)


def test_transform_converts_date_to_datetime():
    """The date column comes back as datetime64."""
    cleaned, _ = transform(raw_frame([{"date": "2024-03-15"}]))

    assert pd.api.types.is_datetime64_any_dtype(cleaned["date"])
    assert cleaned.loc[0, "date"] == pd.Timestamp("2024-03-15")


def test_transform_drops_unparseable_dates():
    """Rows whose date cannot be parsed are dropped and counted."""
    df = raw_frame(
        [
            {"transaction_id": "TXN-001", "date": "2024-01-01"},
            {"transaction_id": "TXN-002", "date": "not-a-date"},
        ]
    )

    cleaned, summary = transform(df)

    assert len(cleaned) == 1
    assert summary.dropped_invalid_date == 1


def test_transform_adds_processed_at_timestamp():
    """Every surviving row gets the same processed_at stamp."""
    cleaned, summary = transform(raw_frame([{"transaction_id": f"TXN-{i}"} for i in range(3)]))

    assert "processed_at" in cleaned.columns
    assert cleaned["processed_at"].nunique() == 1
    assert cleaned.loc[0, "processed_at"] == summary.processed_at
    # Parseable back into a datetime.
    assert pd.Timestamp(summary.processed_at) is not pd.NaT


def test_transform_does_not_mutate_the_input():
    """The caller's DataFrame is left exactly as it was."""
    df = raw_frame([{"transaction_id": "TXN-001"}, {"transaction_id": "TXN-001"}])
    before = df.copy()

    transform(df)

    pd.testing.assert_frame_equal(df, before)


def test_transform_resets_the_index():
    """The cleaned frame has a clean 0..n-1 index."""
    df = raw_frame(
        [
            {"transaction_id": "TXN-001", "amount": ""},
            {"transaction_id": "TXN-002"},
            {"transaction_id": "TXN-003"},
        ]
    )

    cleaned, _ = transform(df)

    assert list(cleaned.index) == [0, 1]


def test_transform_handles_an_empty_frame():
    """An empty input produces an empty output, not an error."""
    df = raw_frame([]).reindex(
        columns=["transaction_id", "date", "amount", "product_id", "store_id"]
    )

    cleaned, summary = transform(df)

    assert cleaned.empty
    assert summary.rows_in == 0
    assert summary.rows_out == 0


def test_transform_raises_on_missing_column():
    """A frame lacking a critical column raises KeyError naming it."""
    df = pd.DataFrame({"transaction_id": ["TXN-001"], "date": ["2024-01-01"]})

    with pytest.raises(KeyError, match="amount"):
        transform(df)


def test_validation_summary_reports_totals():
    """rows_dropped and as_dict() expose the aggregate view."""
    summary = ValidationSummary(rows_in=10, rows_out=7)

    assert summary.rows_dropped == 3
    assert summary.as_dict()["rows_dropped"] == 3


def test_transform_on_bundled_sample_data(sample_csv_path):
    """End-to-end on the shipped sample: every seeded defect is removed."""
    from src.extract import extract

    cleaned, summary = transform(extract(sample_csv_path))

    assert summary.rows_in == 100
    assert summary.dropped_missing_critical == 4  # 2 missing amount, 2 missing store
    assert summary.dropped_non_positive_amount == 2
    assert summary.dropped_duplicate_id == 2
    assert summary.rows_out == 92
    assert cleaned["transaction_id"].is_unique
    assert (cleaned["amount"] > 0).all()
    assert cleaned[["transaction_id", "product_id", "store_id"]].notna().all().all()
