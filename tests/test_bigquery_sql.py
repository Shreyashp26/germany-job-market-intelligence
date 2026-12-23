"""Offline check that the dbt models can be rendered for BigQuery.

There is no BigQuery in the test run, so this renders each model's Jinja with a tiny stand-in for dbt
(ref, source, adapter.dispatch), picks the `bigquery__` version of every cross-database macro,
and checks the result: it must parse as BigQuery SQL and contain no DuckDB-only spellings.
It cannot prove the SQL runs on BigQuery; that is checked by running it for real (see docs/CLOUD.md).
"""
from pathlib import Path

import jinja2
import pytest
import sqlglot

DBT = Path(__file__).resolve().parents[1] / "dbt"
MODELS = sorted((DBT / "models").rglob("*.sql"))


class FakeAdapter:
    def __init__(self, name, module):
        self.name, self.module = name, module

    def dispatch(self, macro_name, _package):
        return getattr(self.module, f"{self.name}__{macro_name}")


def render(model_path: Path, adapter_name: str) -> str:
    env = jinja2.Environment()
    env.globals["return"] = lambda value: value
    adapter = FakeAdapter(adapter_name, None)
    env.globals["adapter"] = adapter  # must exist before the macros module is built
    module = env.from_string((DBT / "macros" / "cross_db.sql").read_text()).module
    adapter.module = module
    env.globals.update({n: getattr(module, n) for n in dir(module) if not n.startswith("_")
                        and "__" not in n})
    env.globals["ref"] = lambda name: f"`proj.jobmarket.{name}`"
    env.globals["source"] = lambda schema, table: f"`proj.{schema}.{table}`"
    return env.from_string(model_path.read_text()).render()


@pytest.mark.parametrize("model", MODELS, ids=lambda p: p.stem)
def test_model_renders_to_valid_bigquery_sql(model):
    sql = render(model, "bigquery")
    sqlglot.parse_one(sql, read="bigquery")  # raises on syntax errors
    for duckdb_only in ("regexp_matches(", "len(", "to_timestamp(", "::date", "regexp_extract(url, 'https"):
        assert duckdb_only not in sql, f"DuckDB-only spelling left in {model.name}: {duckdb_only}"


def test_literal_patterns_become_raw_strings_on_bigquery_only():
    dim = render(DBT / "models" / "marts" / "dim_postings.sql", "bigquery")
    assert "regexp_contains(lower(s.title), r'\\b(senior" in dim
    assert "array_length(regexp_extract_all(lower(p.description_text), r'\\b(und" in dim
    duck = render(DBT / "models" / "marts" / "dim_postings.sql", "duckdb")
    assert "regexp_matches(lower(s.title), '\\b(senior" in duck and "r'\\b" not in duck


def test_expression_patterns_are_not_given_an_r_prefix():
    skills = render(DBT / "models" / "marts" / "fct_posting_skills.sql", "bigquery")
    assert "regexp_contains(lower(p.title || ' ' || p.description_text), s.pattern)" in skills
    stg = render(DBT / "models" / "staging" / "stg_arbeitnow_postings.sql", "bigquery")
    assert "date(timestamp_seconds(created_at))" in stg
    assert "regexp_extract(url, r'https://www\\.arbeitnow" in stg
