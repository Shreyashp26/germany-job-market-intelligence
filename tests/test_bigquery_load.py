"""BigQuery loader tests with a fake client: nothing leaves the computer."""
import json

import pytest

pytest.importorskip("google.cloud.bigquery")

from google.cloud import bigquery

from jobmarket import bigquery_load


class FakeJob:
    def result(self):
        return self


class FakeTable:
    num_rows = 3


class FakeClient:
    def __init__(self):
        self.datasets, self.loads = [], []

    def create_dataset(self, dataset, exists_ok):
        self.datasets.append((dataset.dataset_id, dataset.location, exists_ok))

    def load_table_from_file(self, handle, table_id, job_config):
        self.loads.append({"table": table_id, "config": job_config,
                           "rows": [json.loads(line) for line in handle.read().decode().splitlines()]})
        return FakeJob()

    def get_table(self, table_id):
        return FakeTable()


def write_day(raw, day, slugs):
    folder = raw / "arbeitnow" / f"dt={day}"
    folder.mkdir(parents=True)
    with open(folder / "jobs.jsonl", "w", encoding="utf-8") as f:
        f.writelines(
            json.dumps({"slug": slug, "title": "Dev", "tags": [], "job_types": [],
                        "remote": False, "created_at": 1, "surprise_field": "x"}) + "\n"
            for slug in slugs)


def test_loads_all_days_with_dt_and_replaces_the_table(tmp_path):
    write_day(tmp_path, "2026-12-22", ["a"])
    write_day(tmp_path, "2026-12-23", ["a", "b"])
    client = FakeClient()
    assert bigquery_load.load("my-project", tmp_path, client=client) == 3
    (load,) = client.loads
    assert load["table"] == "my-project.raw.arbeitnow_postings"
    assert load["config"].write_disposition == bigquery.WriteDisposition.WRITE_TRUNCATE
    assert [(r["slug"], r["dt"]) for r in load["rows"]] == [("a", "2026-12-22"), ("a", "2026-12-23"),
                                                            ("b", "2026-12-23")]


def test_dataset_is_created_in_the_eu(tmp_path):
    write_day(tmp_path, "2026-12-22", ["a"])
    client = FakeClient()
    bigquery_load.load("my-project", tmp_path, client=client)
    assert client.datasets == [("raw", "EU", True)]


def test_schema_has_explicit_repeated_lists_and_every_column(tmp_path):
    write_day(tmp_path, "2026-12-22", ["a"])
    client = FakeClient()
    bigquery_load.load("my-project", tmp_path, client=client)
    fields = {f.name: f for f in client.loads[0]["config"].schema}
    assert fields["tags"].mode == "REPEATED" and fields["job_types"].mode == "REPEATED"
    assert fields["created_at"].field_type == "INTEGER" and fields["dt"].field_type == "DATE"
    assert list(fields) == bigquery_load.COLUMNS


def test_unknown_api_fields_are_dropped_not_sent(tmp_path):
    write_day(tmp_path, "2026-12-22", ["a"])
    client = FakeClient()
    bigquery_load.load("my-project", tmp_path, client=client)
    assert "surprise_field" not in client.loads[0]["rows"][0]


def test_columns_match_the_duckdb_table(tmp_path):
    import duckdb

    from jobmarket import load as duck_load

    write_day(tmp_path / "raw", "2026-12-22", ["a"])
    db = tmp_path / "t.duckdb"
    duck_load.load(db, tmp_path / "raw")
    duck_columns = [r[0] for r in duckdb.connect(str(db)).execute(
        "describe raw.arbeitnow_postings").fetchall()]
    assert duck_columns == bigquery_load.COLUMNS


def test_no_raw_files_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="arbeitnow"):
        bigquery_load.load("my-project", tmp_path, client=FakeClient())


def test_missing_project_is_a_clear_error(monkeypatch, capsys):
    monkeypatch.delenv("JOBMARKET_GCP_PROJECT", raising=False)
    with pytest.raises(SystemExit):
        bigquery_load.main([])
    assert "JOBMARKET_GCP_PROJECT" in capsys.readouterr().err
