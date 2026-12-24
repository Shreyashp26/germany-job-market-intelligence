import json

import duckdb

from jobmarket import export


def _con():
    c = duckdb.connect()
    c.execute("create table dim_postings (posting_id varchar, title varchar, company varchar, city varchar, "
              "seniority varchar, description_text varchar, url varchar, is_germany boolean, is_remote boolean, "
              "language varchar, is_tech_role boolean, published_on date)")
    c.execute("create table fct_posting_skills (posting_id varchar, skill varchar, category varchar)")
    for i in range(12):
        c.execute("insert into dim_postings values (?, 'Data Engineer', 'SecretCo', ?, ?, 'private text', "
                  "'https://x', true, false, 'en', true, '2026-12-20')",
                  [str(i), "Berlin" if i < 8 else None, "junior" if i < 6 else "senior"])
        c.execute("insert into fct_posting_skills values (?, 'Python', 'language')", [str(i)])
    c.execute("insert into dim_postings values ('x', 'Chef', 'Other', 'Paris', 'senior', 't', 'u', false, false, "
              "'en', false, '2026-12-20')")
    return c


def test_snapshot_has_counts_but_no_text():
    snap = export.build_snapshot(_con(), "2026-12-24")
    assert snap["germany_postings"] == 12 and snap["tech_postings"] == 12
    assert snap["skills_tech"][0] == {"skill": "Python", "category": "language", "postings": 12, "share_pct": 100.0}
    assert snap["cities_tech"] == [{"city": "Berlin", "postings": 8}] and snap["city_missing_tech"] == 4
    text = json.dumps(snap)
    for private in ("SecretCo", "private text", "https://x", "Data Engineer"):
        assert private not in text


def test_small_cells_are_hidden_and_snapshots_roundtrip(tmp_path):
    c = _con()
    c.execute("update dim_postings set city = 'Tiny' where posting_id in ('0', '1')")
    snap = export.build_snapshot(c, "2026-12-24")
    assert all(r["city"] != "Tiny" for r in snap["cities_tech"])
    export.write_snapshot(snap, tmp_path)
    export.write_snapshot({**snap, "date": "2026-12-25"}, tmp_path)
    assert [s["date"] for s in export.load_snapshots(tmp_path)] == ["2026-12-24", "2026-12-25"]
    assert json.loads((tmp_path / "latest.json").read_text())["date"] == "2026-12-25"


def test_public_app_renders_from_snapshots():
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "public" / "app.py"), default_timeout=30)
    app.run()
    assert not app.exception
    assert app.title[0].value.startswith("Which skills")


def test_junior_senior_groups_under_five_are_hidden():
    c = _con()
    c.execute("insert into fct_posting_skills values ('0', 'Rare', 'x')")  # one junior posting mentions it
    snap = export.build_snapshot(c, "2026-12-24")
    assert all(r["skill"] != "Rare" for r in snap["junior_vs_senior"]["rows"])
    assert any(r["skill"] == "Python" for r in snap["junior_vs_senior"]["rows"])
