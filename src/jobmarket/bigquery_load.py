"""Load the raw JSONL files into Google BigQuery, table raw.arbeitnow_postings.

    python -m jobmarket.bigquery_load --project YOUR_PROJECT_ID

It does for BigQuery what jobmarket.load does for DuckDB: rebuild the table from ALL raw files
(WRITE_TRUNCATE), so running it twice gives the same table. The schema is written out in full rather than
guessed by BigQuery, because empty lists such as "tags": [] cannot be typed by guessing.

Needs the cloud extra (pip install -e ".[cloud]") and a login: gcloud auth application-default login.
The free BigQuery sandbox is enough: batch loads from a file cost nothing.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

DATASET = "raw"
TABLE = "arbeitnow_postings"
LOCATION = "EU"

# (name, type, mode): same columns as the DuckDB table, plus dt (the day of the download).
SCHEMA = [
    ("slug", "STRING", "NULLABLE"),
    ("company_name", "STRING", "NULLABLE"),
    ("title", "STRING", "NULLABLE"),
    ("description", "STRING", "NULLABLE"),
    ("remote", "BOOLEAN", "NULLABLE"),
    ("url", "STRING", "NULLABLE"),
    ("tags", "STRING", "REPEATED"),
    ("job_types", "STRING", "REPEATED"),
    ("location", "STRING", "NULLABLE"),
    ("created_at", "INTEGER", "NULLABLE"),
    ("_source", "STRING", "NULLABLE"),
    ("_fetched_at", "TIMESTAMP", "NULLABLE"),
    ("dt", "DATE", "NULLABLE"),
]
COLUMNS = [name for name, _, _ in SCHEMA]


def rows_with_day(raw_dir: Path) -> Iterator[dict]:
    """Every raw row, plus `dt` taken from its folder name (dt=YYYY-MM-DD)."""
    files = sorted(Path(raw_dir).glob("arbeitnow/dt=*/jobs.jsonl"))
    if not files:
        raise FileNotFoundError(f"No raw files under {raw_dir}/arbeitnow. Run jobmarket.arbeitnow first.")
    for path in files:
        day = path.parent.name.removeprefix("dt=")
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                row = json.loads(line)
                row["dt"] = day
                yield {column: row.get(column) for column in COLUMNS}  # unknown fields are dropped


def load(project: str, raw_dir: Path = Path("data/raw"), dataset: str = DATASET, client=None) -> int:
    """Create the dataset if needed, replace the table, return the number of rows loaded."""
    from google.cloud import bigquery

    client = client or bigquery.Client(project=project, location=LOCATION)
    dataset_ref = bigquery.Dataset(f"{project}.{dataset}")
    dataset_ref.location = LOCATION
    client.create_dataset(dataset_ref, exists_ok=True)

    config = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        schema=[bigquery.SchemaField(name, kind, mode=mode) for name, kind, mode in SCHEMA],
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
    )
    table_id = f"{project}.{dataset}.{TABLE}"
    with tempfile.NamedTemporaryFile("w+b", suffix=".jsonl") as temp:
        for row in rows_with_day(raw_dir):
            temp.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
        temp.flush()
        temp.seek(0)
        client.load_table_from_file(temp, table_id, job_config=config).result()
    return client.get_table(table_id).num_rows


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load raw JSONL into BigQuery.")
    parser.add_argument("--project", default=os.environ.get("JOBMARKET_GCP_PROJECT"),
                        help="Google Cloud project id (or set JOBMARKET_GCP_PROJECT)")
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    args = parser.parse_args(argv)
    if not args.project:
        parser.error("give --project or set JOBMARKET_GCP_PROJECT")
    rows = load(args.project, args.raw)
    print(f"{rows} rows in {args.project}.{DATASET}.{TABLE}")


if __name__ == "__main__":
    main()
