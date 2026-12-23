"""Run the dbt project on a tiny made-up dataset and check the business rules."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from jobmarket import load

ROOT = Path(__file__).resolve().parents[1]
DBT = Path(sys.executable).parent / "dbt"

EN = "We are looking for you to join our team and you will work with the data and we offer a lot " * 3
DE = "Wir suchen dich für unser Team und du arbeitest mit der Datenbank und wir bieten die Chance " * 6


def row(slug, location, text, site="com", title="Data Engineer", remote=False, job_types=()):
    return {"slug": slug, "company_name": "ACME", "title": title, "description": f"<p>{text}</p>",
            "remote": remote, "url": f"https://www.arbeitnow.{site}/jobs/{slug}", "tags": [],
            "job_types": list(job_types), "location": location, "created_at": 1797969663,
            "_source": "arbeitnow", "_fetched_at": "2026-12-22T20:00:00+00:00"}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not DBT.exists():
        pytest.skip("dbt is not installed")
    tmp = tmp_path_factory.mktemp("dbt")
    rows = [
        row("a", "München, Bayern", EN + " Python and SQL, also MySQL and NoSQL, Docker."),
        row("b", "Berlin; Hamburg", DE + " Wir nutzen Python.", title="Senior Data Scientist"),
        row("c", "Berlin", EN, site="co.uk"),
        row("d", "London", EN, site="com"),  # German board, foreign place
        row("e", "Homeoffice", EN, title="Junior Analyst"),
        row("f", None, EN, remote=True),
        row("g", "Gilching, Bayern, Germany", EN, title="Product Manager International Energy"),
        row("h", "Germany (Remote)", EN, title="Data Intern"),
        row("i", "Bayern", EN, title="Analyst", job_types=["Berufseinstieg"]),
        row("j", "Köln", EN, title="Analyst", job_types=["berufserfahren"]),
        row("k", "Ulm", EN, title="Analyst", job_types=["Teamleitung"]),
    ]
    folder = tmp / "raw" / "arbeitnow" / "dt=2026-12-22"
    folder.mkdir(parents=True)
    with open(folder / "jobs.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    db = tmp / "t.duckdb"
    load.load(db, tmp / "raw")
    project = tmp / "dbt"
    shutil.copytree(ROOT / "dbt", project, ignore=shutil.ignore_patterns("target", "logs"))
    env = {**os.environ, "JOBMARKET_DB": str(db), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    result = subprocess.run([str(DBT), "build", "--profiles-dir", "."], cwd=project, env=env,
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout[-3000:]
    return duckdb.connect(str(db), read_only=True)


def one(con, sql):
    return con.execute(sql).fetchall()


def test_german_filter_drops_other_boards_and_foreign_places(built):
    assert one(built, "select posting_id from dim_postings where is_germany order by 1") == [
        ("a",), ("b",), ("e",), ("f",), ("g",), ("h",), ("i",), ("j",), ("k",)]


def test_city_matching_handles_german_names_and_first_of_several(built):
    got = dict(one(built, "select posting_id, city from dim_postings where is_germany"))
    assert got == {"a": "Munich", "b": "Berlin", "e": None, "f": None, "g": "Gilching", "h": None,
                   "i": None, "j": "Cologne", "k": "Ulm"}
    sources = dict(one(built, "select posting_id, city_source from dim_postings where is_germany"))
    assert sources["a"] == "list" and sources["g"] == "parsed" and sources["h"] is None


def test_language_remote_and_seniority(built):
    rows = {r[0]: r[1:] for r in one(
        built, "select posting_id, language, is_remote, seniority from dim_postings where is_germany")}
    assert rows["a"] == ("en", False, "unspecified")
    assert rows["b"] == ("de", False, "senior")
    assert rows["e"] == ("en", True, "junior")
    assert rows["f"][1] is True


def test_skills_use_word_boundaries(built):
    skills = {r[0] for r in one(built, "select skill from fct_posting_skills where posting_id = 'a'")}
    assert {"Python", "SQL", "Docker"} <= skills
    assert "MySQL" in skills  # MySQL is its own skill
    only_sql = one(built, "select count(*) from fct_posting_skills where posting_id='a' and skill='SQL'")
    assert only_sql == [(1,)]


def test_level_uses_title_words_then_tags_and_does_not_trip_on_international(built):
    levels = dict(one(built, "select posting_id, seniority from dim_postings where is_germany"))
    assert levels["g"] == "unspecified"   # "International" must not look like "Intern"
    assert levels["h"] == "student"       # "Data Intern"
    assert levels["i"] == "junior"        # tag: Berufseinstieg
    assert levels["j"] == "experienced"   # tag: berufserfahren
    assert levels["k"] == "senior"        # tag: Teamleitung
    assert levels["b"] == "senior"        # title word wins
