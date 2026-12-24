"""Dashboard tests: the questions (SQL) and a smoke test of the page itself."""
from pathlib import Path

import duckdb
import pytest

from jobmarket import dashboard_data as dd

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def con(tmp_path):
    db = tmp_path / "t.duckdb"
    c = duckdb.connect(str(db))
    c.execute("""
        create table dim_postings as select * from (values
          ('1','Data Engineer','A','2026-12-20'::date,'u1','Berlin', true,  false,'en','junior', true),
          ('2','ML Engineer',  'B','2026-12-21'::date,'u2','Berlin', true,  true, 'de','senior', true),
          ('3','Analyst',      'C','2026-12-21'::date,'u3','Munich', true,  false,'de','junior', true),
          ('4','Analyst UK',   'D','2026-12-21'::date,'u4','London', false, false,'en','junior', true),
          ('5','Sales Manager','E','2026-12-21'::date,'u5','Munich', true,  false,'de','senior', false)
        ) t(posting_id,title,company,published_on,url,city,is_germany,is_remote,language,seniority,is_tech_role)
    """)
    c.execute("""
        create table fct_posting_skills as select * from (values
          ('1','Python','Language'),('1','SQL','Language'),('2','Python','Language'),
          ('3','SQL','Language'),('4','Python','Language')
        ) t(posting_id,skill,category)
    """)
    c.close()
    yield duckdb.connect(str(db), read_only=True)


def test_foreign_postings_are_never_counted(con):
    assert dd.total_postings(con, dd.Filters()) == 4


def test_tech_only_drops_non_tech_titles(con):
    assert dd.total_postings(con, dd.Filters(tech_only=True)) == 3


def test_skill_share_is_relative_to_the_filtered_postings(con):
    rows = dd.skill_demand(con, dd.Filters(tech_only=True)).set_index("skill")
    assert rows.loc["Python", "postings"] == 2 and rows.loc["Python", "share_pct"] == 66.7
    assert rows.loc["SQL", "postings"] == 2


def test_filters_combine(con):
    berlin_junior = dd.Filters(city="Berlin", seniority="junior")
    assert dd.total_postings(con, berlin_junior) == 1
    assert dd.skill_demand(con, berlin_junior)["skill"].tolist() == ["Python", "SQL"]
    assert dd.total_postings(con, dd.Filters(remote_only=True)) == 1
    assert dd.total_postings(con, dd.Filters(language="de")) == 3


def test_no_match_gives_empty_results_not_a_crash(con):
    none = dd.Filters(city="Berlin", language="de", seniority="junior")
    assert dd.total_postings(con, none) == 0
    assert dd.skill_demand(con, none).empty


def test_filter_values_are_parameters_not_sql_text(con):
    evil = dd.Filters(city="Berlin' or '1'='1")
    assert dd.total_postings(con, evil) == 0


def test_postings_per_day_counts_each_day(con):
    days = dd.postings_per_day(con, dd.Filters(tech_only=True))
    assert days["postings"].tolist() == [1, 2]  # 20 Dec: one, 21 Dec: two (UK posting excluded)


def test_top_companies_lists_their_most_mentioned_skills(con):
    rows = dd.top_companies(con, dd.Filters(tech_only=True)).set_index("company")
    assert list(rows.index) == ["A", "B", "C"]
    assert rows.loc["A", "top_skills"] == "Python, SQL"
    assert rows.loc["A", "postings"] == 1 and rows.loc["A", "cities"] == 1


def test_top_companies_respects_the_city_filter(con):
    assert dd.top_companies(con, dd.Filters(city="Munich"))["company"].tolist() == ["C", "E"]


def test_skills_with_gives_the_share_among_postings_that_mention_the_skill(con):
    rows = dd.skills_with(con, dd.Filters(tech_only=True), "Python").set_index("skill")
    assert rows.attrs["base"] == 2           # postings 1 and 2 mention Python
    assert rows.loc["SQL", "postings"] == 1 and rows.loc["SQL", "share_pct"] == 50.0
    assert "Python" not in rows.index


def test_skills_with_unknown_skill_is_empty_not_a_crash(con):
    rows = dd.skills_with(con, dd.Filters(), "Fortran")
    assert rows.empty and rows.attrs["base"] == 0


def test_level_comparison_ignores_the_level_filter(con):
    frame, counts = dd.level_comparison(con, dd.Filters(seniority="senior", tech_only=True))
    assert counts == {"junior": 2, "senior": 1}
    junior = frame[frame["level"] == "junior"].set_index("skill")
    assert junior.loc["SQL", "share_pct"] == 100.0 and junior.loc["Python", "share_pct"] == 50.0


def test_city_options_and_samples(con):
    assert dd.city_options(con)[:1] == ["Berlin"] and set(dd.city_options(con)) == {"Berlin", "Munich"}
    sample = dd.sample_postings(con, dd.Filters(), "SQL")
    assert sorted(sample["title"]) == ["Analyst", "Data Engineer"]


def test_page_renders_with_filters(tmp_path, monkeypatch, con):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    path = tmp_path / "t.duckdb"
    monkeypatch.setenv("JOBMARKET_DB", str(path))
    app = AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=30)
    app.run()
    assert not app.exception
    assert app.metric[0].value == "3"  # tech roles only is on by default
    next(w for w in app.selectbox if w.label == "City").select("Berlin").run()
    assert not app.exception and app.metric[0].value == "2"


def test_page_explains_when_the_database_is_missing(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("JOBMARKET_DB", str(tmp_path / "missing.duckdb"))
    app = AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=30)
    app.run()
    assert "Run the pipeline first" in app.error[0].value


def test_page_explains_when_the_database_is_out_of_date(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    db = tmp_path / "old.duckdb"
    c = duckdb.connect(str(db))
    c.execute("create table dim_postings as select 'x' as posting_id, true as is_germany")
    c.close()
    monkeypatch.setenv("JOBMARKET_DB", str(db))
    app = AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=30)
    app.run()
    assert "out of date" in app.error[0].value


def test_city_options_order_is_stable_when_counts_tie(tmp_path):
    """Streamlit resets a selectbox when its option list changes, so ties must sort the same way every time."""
    c = duckdb.connect(str(tmp_path / "t.duckdb"))
    c.execute("create table dim_postings as select * from (values "
              + ",".join(f"('{i}','{n}',true)" for i, n in enumerate("DBACFE"))
              + ") t(posting_id, city, is_germany)")
    assert {tuple(dd.city_options(c)) for _ in range(20)} == {("A", "B", "C", "D", "E", "F")}


def test_snapshot_copy_does_not_block_a_writer(tmp_path):
    """Regression: an open dashboard connection used to block the pipeline from writing the database."""
    import duckdb

    from jobmarket import dashboard_data as dd

    db = tmp_path / "jobs.duckdb"
    writer = duckdb.connect(str(db))
    writer.execute("create table t as select 1 as x")
    writer.close()
    reader = dd.open_snapshot(db)
    assert reader.execute("select x from t").fetchone() == (1,)
    again = duckdb.connect(str(db))  # would raise IOException if the real file were held open
    again.execute("insert into t values (2)")
    again.close()
    stamp_after = dd.db_stamp(db)
    assert stamp_after > 0
    reader.close()
