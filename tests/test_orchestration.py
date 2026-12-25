"""Run the Dagster pipeline in-process, with the website replaced by a fake."""
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import dagster as dg
import duckdb
import pytest

from jobmarket import arbeitnow, orchestration

ROOT = Path(__file__).resolve().parents[1]
TEXT = "We are looking for you to join our team and you will work with the data " * 5


def fake_ingest(out_dir, max_pages=100, **_):
    rows = [{"slug": f"p{i}", "company_name": "ACME", "title": "Data Engineer",
             "description": f"<p>{TEXT} Python</p>", "remote": False,
             "url": f"https://www.arbeitnow.com/jobs/p{i}", "tags": [], "job_types": [],
             "location": "Berlin", "created_at": 1797969663} for i in range(3)]
    path = arbeitnow.write_partition(rows, Path(out_dir), datetime(2026, 12, 22, tzinfo=UTC))
    return {"pages": 1, "postings": 3, "duplicates_dropped": 0, "file": str(path)}


@pytest.fixture
def settings(tmp_path, monkeypatch):
    if not (Path(sys.executable).parent / "dbt").exists():
        pytest.skip("dbt is not installed")
    monkeypatch.setattr(arbeitnow, "ingest", fake_ingest)
    shutil.copytree(ROOT / "dbt", tmp_path / "dbt", ignore=shutil.ignore_patterns("target", "logs"))
    return orchestration.Settings(raw_dir=str(tmp_path / "raw"), db_path=str(tmp_path / "t.duckdb"),
                                  dbt_dir=str(tmp_path / "dbt"), min_rows=1,
                                  backup_dir=str(tmp_path / "backup"))


def run(settings):
    return dg.materialize(
        [orchestration.raw_arbeitnow_files, orchestration.raw_backup, orchestration.raw_arbeitnow_table,
         orchestration.dbt_models, orchestration.enough_rows],
        resources={"settings": settings}, raise_on_error=False,
    )


def test_full_pipeline_runs_in_order_and_builds_the_marts(settings):
    result = run(settings)
    assert result.success
    con = duckdb.connect(settings.db_path, read_only=True)
    assert con.execute("select count(*) from dim_postings where is_germany").fetchone() == (3,)
    assert con.execute("select postings from mart_skill_demand where skill='Python'").fetchone() == (3,)


def test_quality_check_fails_when_the_table_is_too_small(settings):
    result = run(orchestration.Settings(**{**settings.model_dump(), "min_rows": 100}))
    checks = result.get_asset_check_evaluations()
    assert [c.passed for c in checks] == [False]


def test_failing_dbt_build_fails_the_run(settings, tmp_path):
    (tmp_path / "dbt" / "models" / "marts" / "dim_postings.sql").write_text("select nonsense from nowhere")
    assert not run(settings).success


def test_definitions_have_a_daily_berlin_schedule():
    schedule = orchestration.defs.get_schedule_def("daily_pipeline_schedule")
    assert schedule.cron_schedule == "30 7 * * *"
    assert schedule.execution_timezone == "Europe/Berlin"
    assert json.dumps(sorted(a.key.to_user_string() for a in orchestration.defs.resolve_all_asset_specs())) \
        == json.dumps(["dbt_models", "raw_arbeitnow_files", "raw_arbeitnow_table", "raw_backup", "search_index"])


def test_the_backup_asset_writes_compressed_copies(settings, tmp_path):
    assert run(settings).success
    assert list((tmp_path / "backup").glob("arbeitnow/dt=*/jobs.jsonl.gz"))


def test_the_search_index_asset_rebuilds_after_the_models(settings, monkeypatch):
    import jobmarket.rag.rebuild as rebuild_module

    monkeypatch.setattr(rebuild_module, "rebuild", lambda db_path, *a, **k: 5)
    result = dg.materialize(
        [orchestration.raw_arbeitnow_files, orchestration.raw_arbeitnow_table, orchestration.dbt_models,
         orchestration.search_index],
        resources={"settings": settings}, raise_on_error=False)
    assert result.success
    event = result.get_asset_materialization_events()[-1]
    assert event.materialization.metadata["passages"].value == 5
