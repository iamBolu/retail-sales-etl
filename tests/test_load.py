"""Tests for the load stage."""

from __future__ import annotations

import sqlite3

import pandas as pd
import pytest

from src.load import TABLE_NAME, LoadError, connect, create_table, load


def fetch_all(db_path) -> list[tuple]:
    """Return every row of the transactions table, ordered by id.

    Args:
        db_path: Path to the SQLite database file.

    Returns:
        A list of row tuples.
    """
    with sqlite3.connect(str(db_path)) as conn:
        return conn.execute(
            f"SELECT transaction_id, date, amount, product_id, store_id, processed_at "
            f"FROM {TABLE_NAME} ORDER BY transaction_id"
        ).fetchall()


def test_load_inserts_all_records(tmp_path, clean_df):
    """A fresh database receives every row."""
    db = tmp_path / "retail.db"

    summary = load(clean_df, db_path=db)

    assert summary.rows_received == 3
    assert summary.rows_inserted == 3
    assert summary.rows_skipped == 0
    assert summary.total_rows_in_table == 3
    assert len(fetch_all(db)) == 3


def test_load_creates_the_database_file_and_parent_dirs(tmp_path, clean_df):
    """Missing directories in the db path are created."""
    db = tmp_path / "nested" / "dir" / "retail.db"

    load(clean_df, db_path=db)

    assert db.exists()


def test_load_writes_correct_values(tmp_path, clean_df):
    """Stored values match the source frame, with dates serialised as text."""
    db = tmp_path / "retail.db"

    load(clean_df, db_path=db)
    rows = fetch_all(db)

    assert rows[0] == (
        "TXN-001",
        "2024-01-01",
        10.5,
        "PRD-101",
        "STR-01",
        "2024-06-01T12:00:00+00:00",
    )


def test_load_uses_the_declared_schema(tmp_path, clean_df):
    """The table is created with the documented column types and primary key."""
    db = tmp_path / "retail.db"
    load(clean_df, db_path=db)

    with sqlite3.connect(str(db)) as conn:
        info = conn.execute(f"PRAGMA table_info({TABLE_NAME})").fetchall()

    columns = {row[1]: (row[2], row[5]) for row in info}  # name -> (type, pk)
    assert columns["transaction_id"] == ("TEXT", 1)
    assert columns["date"] == ("TEXT", 0)
    assert columns["amount"] == ("REAL", 0)
    assert columns["product_id"] == ("TEXT", 0)
    assert columns["store_id"] == ("TEXT", 0)
    assert columns["processed_at"] == ("TEXT", 0)


def test_load_skips_duplicate_primary_keys_within_a_run(tmp_path, clean_df):
    """Repeated ids inside one batch insert once and are reported as skipped."""
    db = tmp_path / "retail.db"
    duplicated = pd.concat([clean_df, clean_df], ignore_index=True)

    summary = load(duplicated, db_path=db)

    assert summary.rows_received == 6
    assert summary.rows_inserted == 3
    assert summary.rows_skipped == 3
    assert summary.total_rows_in_table == 3


def test_load_is_idempotent_across_runs(tmp_path, clean_df):
    """Re-running the same load inserts nothing new."""
    db = tmp_path / "retail.db"

    first = load(clean_df, db_path=db)
    second = load(clean_df, db_path=db)

    assert first.rows_inserted == 3
    assert second.rows_inserted == 0
    assert second.rows_skipped == 3
    assert second.total_rows_in_table == 3


def test_load_keeps_the_existing_row_on_conflict(tmp_path, clean_df):
    """An existing row is preserved, not overwritten, by a conflicting insert."""
    db = tmp_path / "retail.db"
    load(clean_df, db_path=db)

    changed = clean_df.copy()
    changed.loc[0, "amount"] = 999.99
    load(changed, db_path=db)

    stored_amount = fetch_all(db)[0][2]
    assert stored_amount == 10.5


def test_load_appends_new_rows_to_an_existing_table(tmp_path, clean_df):
    """New ids are added alongside rows from a previous run."""
    db = tmp_path / "retail.db"
    load(clean_df, db_path=db)

    extra = pd.DataFrame(
        {
            "transaction_id": ["TXN-004"],
            "date": pd.to_datetime(["2024-01-04"]),
            "amount": [40.0],
            "product_id": ["PRD-104"],
            "store_id": ["STR-04"],
            "processed_at": ["2024-06-01T12:00:00+00:00"],
        }
    )
    summary = load(extra, db_path=db)

    assert summary.rows_inserted == 1
    assert summary.total_rows_in_table == 4


def test_load_handles_an_empty_frame(tmp_path, clean_df):
    """Loading zero rows still creates the table and reports zero inserts."""
    db = tmp_path / "retail.db"
    empty = clean_df.iloc[0:0]

    summary = load(empty, db_path=db)

    assert summary.rows_received == 0
    assert summary.rows_inserted == 0
    assert summary.total_rows_in_table == 0
    assert db.exists()


def test_load_accepts_an_injected_connection(clean_df):
    """An in-memory connection can be reused and stays open afterwards."""
    conn = sqlite3.connect(":memory:")
    try:
        summary = load(clean_df, conn=conn)

        assert summary.rows_inserted == 3
        count = conn.execute(f"SELECT COUNT(*) FROM {TABLE_NAME}").fetchone()[0]
        assert count == 3
    finally:
        conn.close()


def test_load_raises_on_missing_column(tmp_path, clean_df):
    """A frame lacking a required column raises KeyError before touching the db."""
    db = tmp_path / "retail.db"

    with pytest.raises(KeyError, match="processed_at"):
        load(clean_df.drop(columns=["processed_at"]), db_path=db)


def test_load_raises_load_error_on_unwritable_path(tmp_path, clean_df):
    """A path that cannot be opened as a database raises LoadError."""
    # A directory can never be opened as a SQLite file.
    directory = tmp_path / "not_a_db"
    directory.mkdir()

    with pytest.raises(LoadError):
        load(clean_df, db_path=directory)


def test_create_table_is_idempotent():
    """Calling create_table twice is harmless."""
    conn = connect(":memory:")
    try:
        create_table(conn)
        create_table(conn)

        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        assert (TABLE_NAME,) in tables
    finally:
        conn.close()
