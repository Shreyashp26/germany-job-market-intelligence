"""Load tests: write tiny raw files, load them, ask DuckDB what is inside."""
import json

import duckdb
import pytest

from jobmarket import load, sql


def write_raw(raw_dir, day, slugs):
    folder = raw_dir / "arbeitnow" / f"dt={day}"
    folder.mkdir(parents=True)
    with open(folder / "jobs.jsonl", "w", encoding="utf-8") as f:
        for slug in slugs:
            row = {"slug": slug, "company_name": "ACME", "title": "Dev", "description": "<p>Python</p>",
                   "remote": False, "url": "https://www.arbeitnow.com/jobs/x", "tags": ["a"],
                   "job_types": [], "location": "Berlin", "created_at": 1797969663,
                   "_source": "arbeitnow", "_fetched_at": "2026-12-22T20:00:00+00:00"}
            f.write(json.dumps(row) + "\n")


def test_loads_rows_and_keeps_the_partition_date(tmp_path):
    write_raw(tmp_path / "raw", "2026-12-22", ["a", "b"])
    db = tmp_path / "t.duckdb"
    assert load.load(db, tmp_path / "raw") == 2
    con = duckdb.connect(str(db))
    assert con.execute("select distinct dt::varchar from raw.arbeitnow_postings").fetchall() == [("2026-12-22",)]
    assert con.execute("select tags from raw.arbeitnow_postings limit 1").fetchone() == (["a"],)


def test_loading_twice_does_not_double_the_rows(tmp_path):
    write_raw(tmp_path / "raw", "2026-12-22", ["a", "b"])
    db = tmp_path / "t.duckdb"
    load.load(db, tmp_path / "raw")
    assert load.load(db, tmp_path / "raw") == 2


def test_several_days_are_stacked(tmp_path):
    write_raw(tmp_path / "raw", "2026-12-22", ["a"])
    write_raw(tmp_path / "raw", "2026-12-23", ["a", "b"])
    assert load.load(tmp_path / "t.duckdb", tmp_path / "raw") == 3


def test_no_raw_files_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="arbeitnow"):
        load.load(tmp_path / "t.duckdb", tmp_path / "raw")


def test_split_queries_skips_comment_only_blocks():
    text = "-- intro\nselect 1;\n-- trailing comment\n"
    assert sql.split_queries(text) == ["-- intro\nselect 1"]


def test_explore_file_runs_end_to_end(tmp_path, capsys):
    write_raw(tmp_path / "raw", "2026-12-22", ["a", "b"])
    db = tmp_path / "t.duckdb"
    load.load(db, tmp_path / "raw")
    sql.run_file(__import__("pathlib").Path("sql/01_explore.sql"), db)
    assert "unique_postings" in capsys.readouterr().out
