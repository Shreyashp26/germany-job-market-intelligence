"""The one-shot pipeline, with the website faked."""
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from jobmarket import arbeitnow, pipeline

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
def folders(tmp_path, monkeypatch):
    if not (Path(sys.executable).parent / "dbt").exists():
        pytest.skip("dbt is not installed")
    monkeypatch.setattr(arbeitnow, "ingest", fake_ingest)
    shutil.copytree(ROOT / "dbt", tmp_path / "dbt", ignore=shutil.ignore_patterns("target", "logs"))
    return tmp_path


def args(folders, *extra):
    return ["--raw", str(folders / "raw"), "--db", str(folders / "t.duckdb"),
            "--dbt-dir", str(folders / "dbt"), *extra]


def test_runs_all_three_steps_and_builds_the_marts(folders, capsys):
    pipeline.main(args(folders, "--min-rows", "1"))
    con = duckdb.connect(str(folders / "t.duckdb"), read_only=True)
    assert con.execute("select count(*) from dim_postings where is_germany").fetchone() == (3,)
    assert "done" in capsys.readouterr().out


def test_too_few_rows_stops_before_dbt(folders):
    with pytest.raises(SystemExit, match="Only 3 rows"):
        pipeline.main(args(folders, "--min-rows", "1000"))
    con = duckdb.connect(str(folders / "t.duckdb"), read_only=True)
    assert con.execute("select count(*) from information_schema.tables where table_name = 'dim_postings'"
                       ).fetchone() == (0,)


def test_a_failing_dbt_build_is_reported(folders):
    (folders / "dbt" / "models" / "marts" / "dim_postings.sql").write_text("select nonsense from nowhere")
    with pytest.raises(SystemExit, match="dbt build failed"):
        pipeline.main(args(folders, "--min-rows", "1"))
