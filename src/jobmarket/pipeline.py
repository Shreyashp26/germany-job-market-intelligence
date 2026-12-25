"""Run the whole pipeline once, without Dagster: download -> load into DuckDB -> dbt build.

    python -m jobmarket.pipeline

Docker Compose runs this before starting the dashboard. Dagster (jobmarket.orchestration) does the same steps
on a schedule with a web UI; this is the plain version for scripts and containers.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from jobmarket import arbeitnow, backup, load

ROOT = Path(__file__).resolve().parents[2]


def run_dbt(dbt_dir: Path, db_path: Path) -> None:
    dbt = Path(sys.executable).parent / "dbt"
    env = {**os.environ, "JOBMARKET_DB": str(db_path), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    result = subprocess.run([str(dbt), "build", "--full-refresh", "--profiles-dir", "."], cwd=dbt_dir, env=env, check=False)
    if result.returncode != 0:
        raise SystemExit("dbt build failed: see the output above (a failing data test counts as a failure).")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Download, load and model the job postings once.")
    parser.add_argument("--raw", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "jobs.duckdb")
    parser.add_argument("--dbt-dir", type=Path, default=ROOT / "dbt")
    parser.add_argument("--max-pages", type=int, default=100)
    parser.add_argument("--backup-dir", type=Path, default=None,
                        help="where to keep compressed copies of the raw files (default: JOBMARKET_BACKUP_DIR or data/backup)")
    parser.add_argument("--no-backup", action="store_true", help="do not back up the raw files")
    parser.add_argument("--skip-rag", action="store_true", help="do not rebuild the search index")
    parser.add_argument("--min-rows", type=int, default=1000,
                        help="stop if the feed returns fewer postings than this (something broke)")
    args = parser.parse_args(argv)

    summary = arbeitnow.ingest(args.raw, max_pages=args.max_pages)
    print(f"downloaded {summary['postings']} postings from {summary['pages']} pages")
    if not args.no_backup:
        folder = args.backup_dir or backup.default_backup_dir()
        print(f"backup to {folder}: {backup.backup_raw(args.raw, folder)}")
    rows = load.load(args.db, args.raw)
    print(f"{rows} rows in raw.arbeitnow_postings")
    if rows < args.min_rows:
        raise SystemExit(f"Only {rows} rows, fewer than --min-rows {args.min_rows}. Not building the models.")
    run_dbt(args.dbt_dir, args.db)
    if not args.skip_rag:
        try:
            from jobmarket.rag.rebuild import rebuild
        except ImportError:
            print("search index not rebuilt: install the extra with  python -m pip install -e '.[rag]'")
        else:
            print(f"search index rebuilt: {rebuild(args.db)} passages")
    print("done: start the dashboard with: streamlit run dashboard/app.py")


if __name__ == "__main__":
    main()
