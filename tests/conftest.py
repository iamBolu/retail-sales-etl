"""Shared pytest fixtures for the ETL test suite."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def project_root() -> Path:
    """Absolute path to the project root, independent of the working directory."""
    return PROJECT_ROOT


@pytest.fixture(scope="session")
def sample_csv_path(project_root: Path) -> Path:
    """Path to the bundled sample dataset."""
    return project_root / "data" / "raw" / "retail_transactions.csv"


@pytest.fixture
def clean_df() -> pd.DataFrame:
    """A small, already-cleaned DataFrame shaped like transform() output."""
    return pd.DataFrame(
        {
            "transaction_id": ["TXN-001", "TXN-002", "TXN-003"],
            "date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
            "amount": [10.5, 20.0, 30.25],
            "product_id": ["PRD-101", "PRD-102", "PRD-103"],
            "store_id": ["STR-01", "STR-02", "STR-03"],
            "processed_at": ["2024-06-01T12:00:00+00:00"] * 3,
        }
    )
