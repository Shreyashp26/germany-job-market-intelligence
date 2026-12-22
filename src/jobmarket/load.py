"""Load the raw JSONL files into DuckDB, table raw.arbeitnow_postings.

    python -m jobmarket.load

The table is rebuilt from ALL files each run (create or replace), so running it twice
gives the same result. Each row keeps `dt` (the folder date) so we know which download
it came from. The same posting can appear on several days; deduplication is a later,
SQL-level job (dbt staging), not done here.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

DEFAULT_DB = Path("data/jobs.duckdb")
DEFAULT_RAW = Path("data/raw")


def load(db_path: Path = DEFAULT_DB, raw_dir: Path = DEFAULT_RAW) -> int:
    pattern = Path(raw_dir) / "arbeitnow" / "dt=*" / "jobs.jsonl"
    if not list(Path(raw_dir).glob("arbeitnow/dt=*/jobs.jsonl")):
        raise FileNotFoundError(f"No raw files match {pattern}. Run jobmarket.arbeitnow first.")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    try:
        con.execute("create schema if not exists raw")
        # Explicit columns: if the API adds or drops a field, we notice instead of guessing.
        con.execute(
            """
            create or replace table raw.arbeitnow_postings as
            select slug, company_name, title, description, remote, url, tags, job_types,
                   location, created_at, _source, _fetched_at, dt
            from read_json(
                ?, format = 'newline_delimited', hive_partitioning = true,
                columns = {
                    slug: 'VARCHAR', company_name: 'VARCHAR', title: 'VARCHAR',
                    description: 'VARCHAR', remote: 'BOOLEAN', url: 'VARCHAR',
                    tags: 'VARCHAR[]', job_types: 'VARCHAR[]', location: 'VARCHAR',
                    created_at: 'BIGINT', _source: 'VARCHAR', _fetched_at: 'TIMESTAMPTZ'
                }
            )
            """,
            [str(pattern)],
        )
        return con.execute("select count(*) from raw.arbeitnow_postings").fetchone()[0]
    finally:
        con.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load raw JSONL into DuckDB.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    args = parser.parse_args(argv)
    print(f"{load(args.db, args.raw)} rows in raw.arbeitnow_postings ({args.db})")


if __name__ == "__main__":
    main()
