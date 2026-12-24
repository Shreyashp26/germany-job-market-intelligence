"""Dagster: run the whole pipeline in order, on a schedule, with a quality check.

    dagster dev -m jobmarket.orchestration      # opens the web UI at http://localhost:3000

Three assets (a table or file the pipeline produces), each depending on the one before:

    raw_arbeitnow_files  ->  raw_arbeitnow_table  ->  dbt_models

A daily schedule runs all three. Dagster remembers every run, shows the dependency graph
and lets you re-run just the step that failed.
"""
import os
import subprocess
import sys
from pathlib import Path

import dagster as dg

from jobmarket import arbeitnow, load

ROOT = Path(__file__).resolve().parents[2]


class Settings(dg.ConfigurableResource):
    """Where things live. Tests point these at a temporary folder."""

    raw_dir: str = str(ROOT / "data" / "raw")
    db_path: str = str(ROOT / "data" / "jobs.duckdb")
    dbt_dir: str = str(ROOT / "dbt")
    max_pages: int = 100
    min_rows: int = 1000  # the feed normally holds about 4,000; far fewer means something broke


@dg.asset(group_name="pipeline", description="Raw Arbeitnow postings as dated JSONL files.")
def raw_arbeitnow_files(context: dg.AssetExecutionContext, settings: Settings) -> dg.MaterializeResult:
    summary = arbeitnow.ingest(Path(settings.raw_dir), max_pages=settings.max_pages)
    context.log.info(summary)
    return dg.MaterializeResult(metadata={k: v for k, v in summary.items() if k != "file"})


@dg.asset(
    deps=[raw_arbeitnow_files],
    group_name="pipeline",
    description="DuckDB table raw.arbeitnow_postings.",
)
def raw_arbeitnow_table(settings: Settings) -> dg.MaterializeResult:
    rows = load.load(Path(settings.db_path), Path(settings.raw_dir))
    return dg.MaterializeResult(metadata={"rows": rows})


@dg.asset_check(asset=raw_arbeitnow_table, description="The table must not be suspiciously small.")
def enough_rows(settings: Settings) -> dg.AssetCheckResult:
    import duckdb

    con = duckdb.connect(settings.db_path, read_only=True)
    try:
        rows = con.execute("select count(*) from raw.arbeitnow_postings").fetchone()[0]
    finally:
        con.close()
    return dg.AssetCheckResult(passed=rows >= settings.min_rows, metadata={"rows": rows})


@dg.asset(
    deps=[raw_arbeitnow_table],
    group_name="pipeline",
    description="Runs `dbt build`: staging, marts and their 15 data tests.",
)
def dbt_models(context: dg.AssetExecutionContext, settings: Settings) -> None:
    dbt = Path(sys.executable).parent / "dbt"
    env = {**os.environ, "JOBMARKET_DB": settings.db_path, "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    result = subprocess.run(
        [str(dbt), "build", "--full-refresh", "--profiles-dir", "."],
        cwd=settings.dbt_dir, env=env, capture_output=True, text=True, check=False,
    )
    context.log.info(result.stdout[-4000:])
    if result.returncode != 0:  # a failing dbt test fails the asset, so bad data is noticed
        raise dg.Failure(description="dbt build failed", metadata={"output": result.stdout[-4000:]})


daily_job = dg.define_asset_job(
    "daily_pipeline", selection=dg.AssetSelection.groups("pipeline"),
)

daily_schedule = dg.ScheduleDefinition(
    job=daily_job, cron_schedule="30 7 * * *", execution_timezone="Europe/Berlin",
)

defs = dg.Definitions(
    assets=[raw_arbeitnow_files, raw_arbeitnow_table, dbt_models],
    asset_checks=[enough_rows],
    jobs=[daily_job],
    schedules=[daily_schedule],
    resources={"settings": Settings()},
)
