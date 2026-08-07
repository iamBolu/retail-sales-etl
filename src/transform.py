"""Transform stage: clean, validate and enrich the extracted transactions.

The transform is deliberately explicit about *why* each row was dropped. Every
rule records a count in the returned :class:`ValidationSummary`, so the
pipeline can report data quality instead of silently shrinking the dataset.

Rules applied, in order:

1. Drop rows missing any critical column.
2. Parse ``date`` to datetime; drop rows whose date cannot be parsed.
3. Parse ``amount`` to float; drop rows that are non-numeric or not positive.
4. Drop duplicate ``transaction_id`` values, keeping the first occurrence.
5. Add a ``processed_at`` UTC timestamp column.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone

import pandas as pd

logger = logging.getLogger(__name__)

# Rows missing any of these cannot be meaningfully loaded or analysed.
CRITICAL_COLUMNS = [
    "transaction_id",
    "date",
    "amount",
    "product_id",
    "store_id",
]

# Column order of the cleaned output.
OUTPUT_COLUMNS = [
    "transaction_id",
    "date",
    "amount",
    "product_id",
    "store_id",
    "processed_at",
]


@dataclass
class ValidationSummary:
    """Counts describing what the transform stage did to the dataset.

    Attributes:
        rows_in: Number of rows received from the extract stage.
        rows_out: Number of rows surviving all validation rules.
        dropped_missing_critical: Rows dropped for a null/blank critical field.
        dropped_invalid_date: Rows dropped because ``date`` could not be parsed.
        dropped_invalid_amount: Rows dropped because ``amount`` was not numeric.
        dropped_non_positive_amount: Rows dropped because ``amount`` <= 0.
        dropped_duplicate_id: Rows dropped as repeat ``transaction_id`` values.
        processed_at: UTC timestamp stamped onto every surviving row.
    """

    rows_in: int = 0
    rows_out: int = 0
    dropped_missing_critical: int = 0
    dropped_invalid_date: int = 0
    dropped_invalid_amount: int = 0
    dropped_non_positive_amount: int = 0
    dropped_duplicate_id: int = 0
    processed_at: str = field(default="")

    @property
    def rows_dropped(self) -> int:
        """Total number of rows removed by the transform stage."""
        return self.rows_in - self.rows_out

    def as_dict(self) -> dict:
        """Return the summary as a plain dictionary (for logging or JSON)."""
        data = asdict(self)
        data["rows_dropped"] = self.rows_dropped
        return data


def _blank_to_na(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Treat empty and whitespace-only strings in ``columns`` as missing.

    ``pandas.read_csv`` already converts empty fields to NaN, but DataFrames
    built in code (or read with ``keep_default_na=False``) may carry literal
    empty strings. Normalising here keeps the null rule consistent.

    Args:
        df: DataFrame to normalise. Not modified in place.
        columns: Columns to normalise.

    Returns:
        A copy of ``df`` with blank strings replaced by ``pd.NA``.
    """
    out = df.copy()
    for column in columns:
        if column not in out.columns:
            continue
        # Only text-like columns can hold blanks; leave numerics/dates alone.
        if pd.api.types.is_numeric_dtype(out[column]) or pd.api.types.is_datetime64_any_dtype(
            out[column]
        ):
            continue
        stripped = out[column].astype("string").str.strip()
        out[column] = stripped.mask(stripped == "", pd.NA)
    return out


def transform(df: pd.DataFrame) -> tuple[pd.DataFrame, ValidationSummary]:
    """Clean and validate raw transaction rows.

    Args:
        df: Raw DataFrame from the extract stage. Not modified in place.

    Returns:
        A ``(cleaned_df, summary)`` tuple. ``cleaned_df`` has the columns in
        :data:`OUTPUT_COLUMNS`, with ``date`` as ``datetime64[ns]``, ``amount``
        as ``float64`` and a reset index. ``summary`` is a
        :class:`ValidationSummary` describing every row that was dropped.

    Raises:
        KeyError: If a critical column is absent from ``df``.
    """
    missing_columns = [column for column in CRITICAL_COLUMNS if column not in df.columns]
    if missing_columns:
        raise KeyError(
            f"Transform requires column(s) missing from the input: "
            f"{', '.join(missing_columns)}"
        )

    summary = ValidationSummary(rows_in=len(df))
    logger.info("Transform: starting with %d row(s)", summary.rows_in)

    working = _blank_to_na(df, CRITICAL_COLUMNS)

    # --- Rule 1: drop rows missing any critical value -----------------------
    before = len(working)
    working = working.dropna(subset=CRITICAL_COLUMNS)
    summary.dropped_missing_critical = before - len(working)
    if summary.dropped_missing_critical:
        logger.warning(
            "Transform: dropped %d row(s) with missing critical values",
            summary.dropped_missing_critical,
        )

    # --- Rule 2: parse dates ------------------------------------------------
    working = working.copy()
    working["date"] = pd.to_datetime(working["date"], errors="coerce", format="mixed")
    before = len(working)
    working = working.dropna(subset=["date"])
    summary.dropped_invalid_date = before - len(working)
    if summary.dropped_invalid_date:
        logger.warning(
            "Transform: dropped %d row(s) with an unparseable date",
            summary.dropped_invalid_date,
        )

    # --- Rule 3: amount must be a positive float ----------------------------
    working["amount"] = pd.to_numeric(working["amount"], errors="coerce")
    before = len(working)
    working = working.dropna(subset=["amount"])
    summary.dropped_invalid_amount = before - len(working)
    if summary.dropped_invalid_amount:
        logger.warning(
            "Transform: dropped %d row(s) with a non-numeric amount",
            summary.dropped_invalid_amount,
        )

    before = len(working)
    working = working[working["amount"] > 0]
    summary.dropped_non_positive_amount = before - len(working)
    if summary.dropped_non_positive_amount:
        logger.warning(
            "Transform: dropped %d row(s) with a zero or negative amount",
            summary.dropped_non_positive_amount,
        )
    working = working.copy()
    working["amount"] = working["amount"].astype(float)

    # --- Rule 4: one row per transaction_id ---------------------------------
    before = len(working)
    working = working.drop_duplicates(subset=["transaction_id"], keep="first")
    summary.dropped_duplicate_id = before - len(working)
    if summary.dropped_duplicate_id:
        logger.warning(
            "Transform: dropped %d duplicate transaction_id row(s)",
            summary.dropped_duplicate_id,
        )

    # --- Rule 5: stamp the processing time ----------------------------------
    processed_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    working["processed_at"] = processed_at
    summary.processed_at = processed_at

    # Normalise identifier columns back to plain str for predictable storage.
    for column in ("transaction_id", "product_id", "store_id"):
        working[column] = working[column].astype(str)

    cleaned = working[OUTPUT_COLUMNS].reset_index(drop=True)
    summary.rows_out = len(cleaned)

    logger.info(
        "Transform: complete - %d row(s) in, %d row(s) out, %d dropped",
        summary.rows_in,
        summary.rows_out,
        summary.rows_dropped,
    )
    return cleaned, summary
