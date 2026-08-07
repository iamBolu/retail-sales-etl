# Retail Sales ETL Pipeline

An end-to-end ETL pipeline that extracts retail transaction data from a CSV source, transforms and validates it, and loads it into a structured SQLite database for analytics and reporting.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas-2.x%20%7C%203.x-150458?logo=pandas&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-3-003B57?logo=sqlite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)
![Pytest](https://img.shields.io/badge/Tests-40%20passing-0A9EDC?logo=pytest&logoColor=white)
![CI](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)

---

## Architecture

```
        ┌──────────────────────────────┐
        │          SOURCE              │
        │ data/raw/                    │
        │   retail_transactions.csv    │
        │   (100 rows, 8 seeded flaws) │
        └───────────────┬──────────────┘
                        │
                        ▼
        ┌──────────────────────────────┐
        │  1. EXTRACT   src/extract.py │
        ├──────────────────────────────┤
        │ • read CSV as raw text       │
        │ • verify required columns    │
        │ • log row count              │
        │ • raise ExtractError on      │
        │   missing / malformed input  │
        └───────────────┬──────────────┘
                        │  raw DataFrame
                        ▼
        ┌──────────────────────────────┐
        │  2. TRANSFORM src/transform.py│
        ├──────────────────────────────┤
        │ • drop null critical fields  │
        │ • parse date  → datetime     │
        │ • parse amount → positive    │
        │   float                      │
        │ • drop duplicate txn ids     │
        │ • add processed_at (UTC)     │
        │ → ValidationSummary          │
        └───────────────┬──────────────┘
                        │  clean DataFrame
                        ▼
        ┌──────────────────────────────┐
        │  3. LOAD      src/load.py    │
        ├──────────────────────────────┤
        │ • connect to SQLite          │
        │ • CREATE TABLE IF NOT EXISTS │
        │ • INSERT OR IGNORE (skips    │
        │   duplicate primary keys)    │
        │ → LoadSummary                │
        └───────────────┬──────────────┘
                        │
                        ▼
        ┌──────────────────────────────┐
        │          SINK                │
        │ data/retail.db               │
        │   table: transactions        │
        └──────────────────────────────┘

  Orchestrated by src/pipeline.py  •  Entry point: main.py
  Every stage logs start / completion; failures are logged and re-raised
  as PipelineError so the process exits non-zero.
```

---

## Tech stack

| Layer | Choice |
|---|---|
| Language | Python 3.10+ |
| Transformation | Pandas |
| Storage | SQLite (standard library `sqlite3`) |
| Testing | pytest |
| Containerization | Docker (`python:3.10-slim`) |
| CI/CD | GitHub Actions |

No PySpark, no external services — the whole pipeline runs locally in under a second.

---

## Data contract

**Source** — `data/raw/retail_transactions.csv`

| Column | Type | Notes |
|---|---|---|
| `transaction_id` | string | Unique per transaction |
| `date` | string | ISO date, e.g. `2024-06-12` |
| `amount` | string | Parsed to a positive float |
| `product_id` | string | e.g. `PRD-124` |
| `store_id` | string | e.g. `STR-05` |

**Sink** — `data/retail.db`, table `transactions`

```sql
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id TEXT PRIMARY KEY,
    date           TEXT,
    amount         REAL,
    product_id     TEXT,
    store_id       TEXT,
    processed_at   TEXT
);
```

The primary key makes the load **idempotent**: re-running the pipeline over the same source inserts nothing new and overwrites nothing.

### Validation rules

| Rule | Action | Reported as |
|---|---|---|
| Null/blank in any critical column | drop row | `dropped_missing_critical` |
| Unparseable `date` | drop row | `dropped_invalid_date` |
| Non-numeric `amount` | drop row | `dropped_invalid_amount` |
| `amount` <= 0 | drop row | `dropped_non_positive_amount` |
| Repeated `transaction_id` | keep first | `dropped_duplicate_id` |

The bundled sample data deliberately contains 8 flawed rows (2 missing `amount`, 2 missing `store_id`, 2 negative `amount`, 2 duplicate `transaction_id`) so the transform stage has real work to do.

---

## Run it locally

**1. Clone and enter the project**

```bash
git clone <your-repo-url> && cd retail-sales-etl
```

**2. Create a virtual environment**

```bash
python3 -m venv .venv && source .venv/bin/activate
```

On Windows: `python -m venv .venv && .venv\Scripts\activate`

**3. Install dependencies**

```bash
pip install -r requirements.txt
```

**4. Run the pipeline**

```bash
python main.py
```

**5. Inspect the result**

```bash
sqlite3 data/retail.db "SELECT store_id, COUNT(*), ROUND(SUM(amount),2) FROM transactions GROUP BY store_id;"
```

### Command line options

```bash
python main.py --source data/raw/retail_transactions.csv --db data/retail.db --verbose
```

| Flag | Default | Purpose |
|---|---|---|
| `--source` | `data/raw/retail_transactions.csv` | Input CSV path |
| `--db` | `data/retail.db` | Output SQLite path |
| `-v`, `--verbose` | off | DEBUG-level logging |

Exit code is `0` on success and `1` if any stage fails.

---

## Run with Docker

**Build the image**

```bash
docker build -t retail-sales-etl .
```

**Run the pipeline**

```bash
docker run --rm retail-sales-etl
```

**Persist the database on the host** (so `data/retail.db` survives the container)

```bash
docker run --rm -v "$(pwd)/data:/app/data" retail-sales-etl
```

**Run the tests inside the image**

```bash
docker run --rm retail-sales-etl pytest -v
```

---

## Run the tests

```bash
pytest -v
```

40 tests cover all three stages:

- **`test_extract.py`** — correct row count, required columns, raw values preserved, and `ExtractError` on a missing file, a directory, an empty file, a missing column, and malformed CSV.
- **`test_transform.py`** — nulls and blanks removed, duplicates removed (keep-first), negative/zero/non-numeric amounts rejected, dates parsed, `processed_at` added, input frame never mutated, and the seeded defects in the sample data all caught.
- **`test_load.py`** — records inserted with the right values and schema, duplicate primary keys skipped within a batch and across runs, existing rows preserved on conflict, empty frames handled, and `LoadError` on an unwritable path.

---

## Sample output

```
$ python main.py

2026-08-06 16:31:12 | INFO     | src.pipeline   | ======================================================================
2026-08-06 16:31:12 | INFO     | src.pipeline   | Pipeline: run started (source=data/raw/retail_transactions.csv, db=data/retail.db)
2026-08-06 16:31:12 | INFO     | src.pipeline   | ======================================================================
2026-08-06 16:31:12 | INFO     | src.pipeline   | Stage 1/3 - EXTRACT: starting
2026-08-06 16:31:12 | INFO     | src.extract    | Extract: reading source file data/raw/retail_transactions.csv
2026-08-06 16:31:12 | INFO     | src.extract    | Extract: loaded 100 row(s) from data/raw/retail_transactions.csv
2026-08-06 16:31:12 | INFO     | src.pipeline   | Stage 1/3 - EXTRACT: complete (100 row(s))
2026-08-06 16:31:12 | INFO     | src.pipeline   | Stage 2/3 - TRANSFORM: starting
2026-08-06 16:31:12 | INFO     | src.transform  | Transform: starting with 100 row(s)
2026-08-06 16:31:12 | WARNING  | src.transform  | Transform: dropped 4 row(s) with missing critical values
2026-08-06 16:31:12 | WARNING  | src.transform  | Transform: dropped 2 row(s) with a zero or negative amount
2026-08-06 16:31:12 | WARNING  | src.transform  | Transform: dropped 2 duplicate transaction_id row(s)
2026-08-06 16:31:12 | INFO     | src.transform  | Transform: complete - 100 row(s) in, 92 row(s) out, 8 dropped
2026-08-06 16:31:12 | INFO     | src.pipeline   | Stage 2/3 - TRANSFORM: complete (92 row(s))
2026-08-06 16:31:12 | INFO     | src.pipeline   | Stage 3/3 - LOAD: starting
2026-08-06 16:31:12 | INFO     | src.load       | Load: writing 92 row(s) to data/retail.db
2026-08-06 16:31:12 | INFO     | src.load       | Load: inserted 92 row(s), skipped 0 duplicate(s); table now holds 92 row(s)
2026-08-06 16:31:12 | INFO     | src.pipeline   | Stage 3/3 - LOAD: complete (92 row(s))
2026-08-06 16:31:12 | INFO     | src.pipeline   | Pipeline: run finished successfully
```

Followed by the run summary:

```
==============================================================
  RETAIL SALES ETL - RUN SUMMARY
==============================================================
  Source file           : data/raw/retail_transactions.csv
  Database              : data/retail.db
--------------------------------------------------------------
  Rows extracted        : 100
  Rows after transform  : 92
  Rows loaded           : 92
--------------------------------------------------------------
  Rows dropped in transform
    missing critical    : 4
    invalid date        : 0
    invalid amount      : 0
    non-positive amount : 2
    duplicate id        : 2
    total dropped       : 8
--------------------------------------------------------------
  Rows skipped in load  : 0 (already in database)
  Total rows in table   : 92
  Processed at (UTC)    : 2026-08-06T20:31:12+00:00
==============================================================
```

Running it a **second time** demonstrates idempotency — `Rows loaded: 0`, `Rows skipped in load: 92 (already in database)`, table still holds 92 rows.

Querying the result:

```
$ sqlite3 data/retail.db "SELECT * FROM transactions LIMIT 3;"
TXN-00001|2024-06-12|104.63|PRD-124|STR-05|2026-08-06T20:31:12+00:00
TXN-00002|2024-03-03|204.76|PRD-124|STR-02|2026-08-06T20:31:12+00:00
TXN-00003|2024-06-22|667.89|PRD-118|STR-02|2026-08-06T20:31:12+00:00
```

---

## Continuous integration

`.github/workflows/ci.yml` runs on every push and pull request to `main`:

1. Check out the code
2. Set up Python 3.10 (with pip caching)
3. Install dependencies from `requirements.txt`
4. Run `pytest -v`
5. Run the pipeline end-to-end as a smoke test

---

## Folder structure

```
retail-sales-etl/
├── data/
│   ├── raw/
│   │   └── retail_transactions.csv   # sample input data (100 rows)
│   └── retail.db                     # generated by the pipeline (gitignored)
├── src/
│   ├── __init__.py
│   ├── extract.py                    # load data from CSV
│   ├── transform.py                  # clean, validate, transform
│   ├── load.py                       # load into SQLite
│   └── pipeline.py                   # orchestrates E, T, L
├── tests/
│   ├── __init__.py
│   ├── conftest.py                   # shared fixtures
│   ├── test_extract.py
│   ├── test_transform.py
│   └── test_load.py
├── .github/
│   └── workflows/
│       └── ci.yml                    # GitHub Actions CI pipeline
├── .gitignore
├── Dockerfile
├── requirements.txt
├── README.md
└── main.py                           # entry point
```

---

## Design notes

- **Extract is deliberately "dumb".** It reads every column as text so malformed values survive into the transform stage and get counted, instead of being silently coerced at read time.
- **Every dropped row is accounted for.** `ValidationSummary` reports a count per rule, so a shrinking dataset is always explainable.
- **Ragged CSV rows fail loudly.** `index_col=False` plus promoting pandas' `ParserWarning` to an error prevents surplus fields from being quietly absorbed into an index.
- **Loads are idempotent.** `INSERT OR IGNORE` against a `TEXT PRIMARY KEY` means a re-run is a no-op rather than a duplication or an overwrite.
- **No print statements.** All output goes through the `logging` module, configured once in `pipeline.configure_logging()`.

---

## Author

**Ireoluwa Onamusi**
