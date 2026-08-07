"""Load stage: persist cleaned transactions into a SQLite database.

``transaction_id`` is the primary key, so re-running the pipeline over the same
source is safe: existing rows are skipped rather than duplicated or
overwritten (``INSERT OR IGNORE``).
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# Default database location, relative to the project root.
DEFAULT_DB_PATH = Path("data/retail.db")

TABLE_NAME = "transactions"

CREATE_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
    transaction_id TEXT PRIMARY KEY,
    date           TEXT,
    amount         REAL,
    product_id     TEXT,
    store_id       TEXT,
    processed_at   TEXT
)
"""

INSERT_SQL = f"""
INSERT OR IGNORE INTO {TABLE_NAME}
    (transaction_id, date, amount, product_id, store_id, processed_at)
VALUES (?, ?, ?, ?, ?, ?)
"""

# Column order expected by INSERT_SQL.
COLUMNS = [
    "transaction_id",
    "date",
    "amount",
    "product_id",
    "store_id",
    "processed_at",
]


class LoadError(Exception):
    """Raised when the database cannot be reached or written to."""


@dataclass
class LoadSummary:
    """Counts describing the outcome of a load.

    Attributes:
        rows_received: Rows handed to the loader.
        rows_inserted: Rows actually written (new primary keys).
        rows_skipped: Rows ignored because the primary key already existed.
        total_rows_in_table: Row count of the table after the load.
        db_path: Path of the database that was written to.
    """

    rows_received: int = 0
    rows_inserted: int = 0
    rows_skipped: int = 0
    total_rows_in_table: int = 0
    db_path: str = ""

    def as_dict(self) -> dict:
        """Return the summary as a plain dictionary (for logging or JSON)."""
        return {
            "rows_received": self.rows_received,
            "rows_inserted": self.rows_inserted,
            "rows_skipped": self.rows_skipped,
            "total_rows_in_table": self.total_rows_in_table,
            "db_path": self.db_path,
        }


def connect(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection, creating parent directories as needed.

    Args:
        db_path: Filesystem path to the SQLite database file. The special
            value ``":memory:"`` is supported for tests.

    Returns:
        An open :class:`sqlite3.Connection`.

    Raises:
        LoadError: If the database cannot be opened.
    """
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    try:
        return sqlite3.connect(str(db_path))
    except sqlite3.Error as exc:
        raise LoadError(f"Could not open SQLite database at {db_path}: {exc}") from exc


def create_table(conn: sqlite3.Connection) -> None:
    """Create the ``transactions`` table if it does not already exist.

    Args:
        conn: An open SQLite connection.

    Raises:
        LoadError: If the statement fails.
    """
    try:
        conn.execute(CREATE_TABLE_SQL)
        conn.commit()
    except sqlite3.Error as exc:
        raise LoadError(f"Could not create table '{TABLE_NAME}': {exc}") from exc
    logger.debug("Load: table '%s' is ready", TABLE_NAME)


def _to_records(df: pd.DataFrame) -> list[tuple]:
    """Convert a cleaned DataFrame into SQLite-friendly parameter tuples.

    ``date`` is serialised to ``YYYY-MM-DD`` text and ``amount`` to a float, to
    match the declared table schema.

    Args:
        df: Cleaned DataFrame containing at least :data:`COLUMNS`.

    Returns:
        A list of tuples ordered to match :data:`INSERT_SQL`.

    Raises:
        KeyError: If a required column is missing.
    """
    missing = [column for column in COLUMNS if column not in df.columns]
    if missing:
        raise KeyError(
            f"Load requires column(s) missing from the input: {', '.join(missing)}"
        )

    prepared = df[COLUMNS].copy()
    prepared["date"] = pd.to_datetime(prepared["date"]).dt.strftime("%Y-%m-%d")
    prepared["amount"] = prepared["amount"].astype(float)
    for column in ("transaction_id", "product_id", "store_id", "processed_at"):
        prepared[column] = prepared[column].astype(str)

    return list(prepared.itertuples(index=False, name=None))


def load(
    df: pd.DataFrame,
    db_path: str | Path = DEFAULT_DB_PATH,
    conn: sqlite3.Connection | None = None,
) -> LoadSummary:
    """Insert cleaned transactions into SQLite, skipping duplicate keys.

    Args:
        df: Cleaned DataFrame from the transform stage.
        db_path: Database file to write to. Ignored when ``conn`` is given.
        conn: Optional existing connection to reuse (mainly for tests). When
            supplied it is *not* closed by this function.

    Returns:
        A :class:`LoadSummary` with insert/skip counts.

    Raises:
        LoadError: If the insert fails.
        KeyError: If ``df`` is missing a required column.
    """
    records = _to_records(df)
    summary = LoadSummary(rows_received=len(records), db_path=str(db_path))

    owns_connection = conn is None
    connection = conn if conn is not None else connect(db_path)
    logger.info(
        "Load: writing %d row(s) to %s", summary.rows_received, summary.db_path
    )

    try:
        create_table(connection)
        # total_changes is cumulative for the connection, so diff around the
        # insert; INSERT OR IGNORE does not count the rows it skips.
        changes_before = connection.total_changes
        connection.executemany(INSERT_SQL, records)
        summary.rows_inserted = connection.total_changes - changes_before
        connection.commit()

        summary.rows_skipped = summary.rows_received - summary.rows_inserted
        summary.total_rows_in_table = connection.execute(
            f"SELECT COUNT(*) FROM {TABLE_NAME}"
        ).fetchone()[0]
    except sqlite3.Error as exc:
        connection.rollback()
        raise LoadError(f"Failed to insert rows into '{TABLE_NAME}': {exc}") from exc
    finally:
        if owns_connection:
            connection.close()

    logger.info(
        "Load: inserted %d row(s), skipped %d duplicate(s); table now holds %d row(s)",
        summary.rows_inserted,
        summary.rows_skipped,
        summary.total_rows_in_table,
    )
    return summary
