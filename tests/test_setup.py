"""Smoke test: the tools we build on are installed and work together."""
import duckdb
import requests  # noqa: F401  (imported only to prove it is installed)


def test_duckdb_runs_sql():
    assert duckdb.connect().execute("select 6 * 7 as answer").fetchone() == (42,)
