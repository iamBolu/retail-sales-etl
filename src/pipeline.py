"""Pipeline orchestration: run extract -> transform -> load in sequence.

Each stage logs its start and completion. Any failure is logged with a full
traceback and re-raised as a :class:`PipelineError` so the caller (``main.py``)
can exit with a non-zero status instead of failing silently.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from src import extract as extract_module
from src import load as load_module
from src import transform as transform_module
from src.load import LoadSummary
from src.transform import ValidationSummary

logger = logging.getLogger(__name__)


class PipelineError(Exception):
    """Raised when any stage of the pipeline fails."""


@dataclass
class PipelineResult:
    """End-to-end outcome of a pipeline run.

    Attributes:
        rows_extracted: Rows read from the CSV source.
        validation: Summary returned by the transform stage.
        load: Summary returned by the load stage.
        source_path: Path of the CSV that was read.
        db_path: Path of the SQLite database that was written.
    """

    rows_extracted: int
    validation: ValidationSummary
    load: LoadSummary
    source_path: str
    db_path: str

    @property
    def rows_transformed(self) -> int:
        """Rows surviving the transform stage."""
        return self.validation.rows_out

    @property
    def rows_loaded(self) -> int:
        """Rows actually inserted into the database."""
        return self.load.rows_inserted

    def as_dict(self) -> dict:
        """Return the whole result as a nested plain dictionary."""
        return {
            "source_path": self.source_path,
            "db_path": self.db_path,
            "rows_extracted": self.rows_extracted,
            "rows_transformed": self.rows_transformed,
            "rows_loaded": self.rows_loaded,
            "validation": self.validation.as_dict(),
            "load": self.load.as_dict(),
        }


def configure_logging(level: int = logging.INFO) -> None:
    """Set up console logging for the pipeline.

    Safe to call more than once; existing handlers are left untouched.

    Args:
        level: Logging level for the root logger.
    """
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)-14s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def run(
    source_path: str | Path = extract_module.DEFAULT_SOURCE_PATH,
    db_path: str | Path = load_module.DEFAULT_DB_PATH,
) -> PipelineResult:
    """Run the full ETL pipeline.

    Args:
        source_path: CSV file to extract from.
        db_path: SQLite database to load into.

    Returns:
        A :class:`PipelineResult` describing every stage.

    Raises:
        PipelineError: If any stage fails. The original exception is chained.
    """
    logger.info("=" * 70)
    logger.info("Pipeline: run started (source=%s, db=%s)", source_path, db_path)
    logger.info("=" * 70)

    # --- Extract ------------------------------------------------------------
    logger.info("Stage 1/3 - EXTRACT: starting")
    try:
        raw_df = extract_module.extract(source_path)
    except Exception as exc:
        logger.error("Stage 1/3 - EXTRACT: failed: %s", exc, exc_info=True)
        raise PipelineError(f"Extract stage failed: {exc}") from exc
    logger.info("Stage 1/3 - EXTRACT: complete (%d row(s))", len(raw_df))

    # --- Transform ----------------------------------------------------------
    logger.info("Stage 2/3 - TRANSFORM: starting")
    try:
        clean_df, validation = transform_module.transform(raw_df)
    except Exception as exc:
        logger.error("Stage 2/3 - TRANSFORM: failed: %s", exc, exc_info=True)
        raise PipelineError(f"Transform stage failed: {exc}") from exc
    logger.info("Stage 2/3 - TRANSFORM: complete (%d row(s))", validation.rows_out)

    # --- Load ---------------------------------------------------------------
    logger.info("Stage 3/3 - LOAD: starting")
    try:
        load_summary = load_module.load(clean_df, db_path=db_path)
    except Exception as exc:
        logger.error("Stage 3/3 - LOAD: failed: %s", exc, exc_info=True)
        raise PipelineError(f"Load stage failed: {exc}") from exc
    logger.info("Stage 3/3 - LOAD: complete (%d row(s))", load_summary.rows_inserted)

    result = PipelineResult(
        rows_extracted=len(raw_df),
        validation=validation,
        load=load_summary,
        source_path=str(source_path),
        db_path=str(db_path),
    )

    logger.info("Pipeline: run finished successfully")
    return result
