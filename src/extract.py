"""Extract stage: read raw retail transaction data from a CSV source.

This module is intentionally "dumb": it reads the file as-is (everything as
text) and performs only structural validation. All cleaning and type coercion
belongs to the transform stage, so that the transform summary can honestly
report on every problem found in the raw data.
"""

from __future__ import annotations

import logging
import warnings
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# Default location of the raw source file, relative to the project root.
DEFAULT_SOURCE_PATH = Path("data/raw/retail_transactions.csv")

# Columns the raw file must contain for the pipeline to be able to run at all.
REQUIRED_COLUMNS = [
    "transaction_id",
    "date",
    "amount",
    "product_id",
    "store_id",
]


class ExtractError(Exception):
    """Raised when the source file is missing, unreadable, or malformed."""


def extract(source_path: str | Path = DEFAULT_SOURCE_PATH) -> pd.DataFrame:
    """Load retail transactions from a CSV file into a DataFrame.

    Every column is read as a string so that malformed values (e.g. an amount
    of ``"N/A"``) survive extraction intact and can be reported by the
    transform stage rather than silently coerced here.

    Args:
        source_path: Path to the CSV file to read. Defaults to
            ``data/raw/retail_transactions.csv``.

    Returns:
        A DataFrame containing the raw rows, with all values as strings.

    Raises:
        ExtractError: If the file does not exist, is not a file, is empty,
            cannot be parsed as CSV, or is missing required columns.
    """
    path = Path(source_path)
    logger.info("Extract: reading source file %s", path)

    if not path.exists():
        raise ExtractError(f"Source file not found: {path}")
    if not path.is_file():
        raise ExtractError(f"Source path is not a file: {path}")

    try:
        # dtype=str keeps raw values verbatim and index_col=False stops pandas
        # from quietly turning surplus fields in a ragged row into an index.
        # Promoting ParserWarning to an error means such rows fail loudly here
        # instead of losing data on the way through.
        with warnings.catch_warnings():
            warnings.simplefilter("error", pd.errors.ParserWarning)
            df = pd.read_csv(path, dtype=str, index_col=False)
    except pd.errors.EmptyDataError as exc:
        raise ExtractError(f"Source file is empty: {path}") from exc
    except (pd.errors.ParserError, pd.errors.ParserWarning) as exc:
        raise ExtractError(f"Source file is malformed CSV: {path} ({exc})") from exc
    except UnicodeDecodeError as exc:
        raise ExtractError(f"Source file is not valid UTF-8 text: {path}") from exc

    missing = [column for column in REQUIRED_COLUMNS if column not in df.columns]
    if missing:
        raise ExtractError(
            f"Source file {path} is missing required column(s): {', '.join(missing)}. "
            f"Found columns: {', '.join(df.columns)}"
        )

    logger.info("Extract: loaded %d row(s) from %s", len(df), path)
    return df
