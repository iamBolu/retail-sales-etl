"""Entry point for the Retail Sales ETL Pipeline.

Usage::

    python main.py
    python main.py --source data/raw/retail_transactions.csv --db data/retail.db
    python main.py --verbose
"""

from __future__ import annotations

import argparse
import logging
import sys

from src import extract, load, pipeline

logger = logging.getLogger("main")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command line arguments.

    Args:
        argv: Argument list to parse. Defaults to ``sys.argv[1:]``.

    Returns:
        The parsed arguments namespace.
    """
    parser = argparse.ArgumentParser(
        prog="retail-sales-etl",
        description="Extract, transform and load retail transaction data into SQLite.",
    )
    parser.add_argument(
        "--source",
        default=str(extract.DEFAULT_SOURCE_PATH),
        help="Path to the raw CSV file (default: %(default)s)",
    )
    parser.add_argument(
        "--db",
        default=str(load.DEFAULT_DB_PATH),
        help="Path to the SQLite database file (default: %(default)s)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable DEBUG level logging.",
    )
    return parser.parse_args(argv)


def print_summary(result: pipeline.PipelineResult) -> None:
    """Log a human-readable summary of a completed pipeline run.

    Args:
        result: The result returned by :func:`src.pipeline.run`.
    """
    validation = result.validation
    load_summary = result.load

    lines = [
        "",
        "=" * 62,
        "  RETAIL SALES ETL - RUN SUMMARY",
        "=" * 62,
        f"  Source file           : {result.source_path}",
        f"  Database              : {result.db_path}",
        "-" * 62,
        f"  Rows extracted        : {result.rows_extracted}",
        f"  Rows after transform  : {result.rows_transformed}",
        f"  Rows loaded           : {result.rows_loaded}",
        "-" * 62,
        "  Rows dropped in transform",
        f"    missing critical    : {validation.dropped_missing_critical}",
        f"    invalid date        : {validation.dropped_invalid_date}",
        f"    invalid amount      : {validation.dropped_invalid_amount}",
        f"    non-positive amount : {validation.dropped_non_positive_amount}",
        f"    duplicate id        : {validation.dropped_duplicate_id}",
        f"    total dropped       : {validation.rows_dropped}",
        "-" * 62,
        f"  Rows skipped in load  : {load_summary.rows_skipped} (already in database)",
        f"  Total rows in table   : {load_summary.total_rows_in_table}",
        f"  Processed at (UTC)    : {validation.processed_at}",
        "=" * 62,
        "",
    ]
    for line in lines:
        logger.info(line)


def main(argv: list[str] | None = None) -> int:
    """Run the pipeline and report the outcome.

    Args:
        argv: Argument list to parse. Defaults to ``sys.argv[1:]``.

    Returns:
        ``0`` on success, ``1`` if the pipeline failed.
    """
    args = parse_args(argv)
    pipeline.configure_logging(logging.DEBUG if args.verbose else logging.INFO)

    try:
        result = pipeline.run(source_path=args.source, db_path=args.db)
    except pipeline.PipelineError as exc:
        logger.error("Pipeline aborted: %s", exc)
        return 1

    print_summary(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
